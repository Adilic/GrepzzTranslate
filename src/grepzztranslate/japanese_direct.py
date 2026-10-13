"""Offline Japanese-to-Chinese inference from pinned ONNX data files."""
import json
import time
from pathlib import Path


class TranslationLimitError(ValueError):
    """A user-facing message written here, never supplied by the runtime."""


class TranslationTimeoutError(TimeoutError):
    """A user-facing generation deadline message."""


class JapaneseDirectService:
    FILES = ('encoder.onnx', 'cross_kv.onnx', 'decoder_step.onnx', 'config.json', 'tokenizer.json')

    def __init__(self, root: Path):
        self.root = root
        self._engine = None

    def available(self) -> bool:
        try:
            if not all((self.root / name).is_file() and (self.root / name).stat().st_size for name in self.FILES):
                return False
            metadata = json.loads((self.root / 'metadata.json').read_text(encoding='utf-8'))
            return isinstance(metadata, dict) and metadata.get('backend') == 'nanosakura-onnx-int8' and metadata.get('format_version') == 1
        except (OSError, ValueError):
            return False

    def _load(self):
        if self._engine is None:
            import onnxruntime as ort
            from tokenizers import Tokenizer
            ort.disable_telemetry_events()
            cfg = json.loads((self.root / 'config.json').read_text(encoding='utf-8'))
            tokenizer = Tokenizer.from_file(str(self.root / 'tokenizer.json'))
            tokenizer.no_truncation()
            tokenizer.no_padding()
            options = ort.SessionOptions()
            options.intra_op_num_threads = 4
            options.inter_op_num_threads = 1
            options.enable_mem_pattern = False
            # Local model files only, standard CPU operators, no custom code libraries.
            sessions = [ort.InferenceSession(str(self.root / name), sess_options=options,
                                            providers=['CPUExecutionProvider'])
                        for name in self.FILES[:3]]
            self._engine = (cfg, tokenizer, sessions)
        return self._engine

    def translate(self, text: str) -> str:
        if not text.strip():
            raise ValueError('没有可翻译的日语文字。')
        if len(text) > 1200:
            raise ValueError('选区文字超过 1200 字符，请分段选择。')
        if not self.available():
            raise RuntimeError('日中模型资源不完整，请重新安装模型。')
        try:
            return self._generate(text)
        except (TranslationLimitError, TranslationTimeoutError) as exc:
            raise RuntimeError(str(exc)) from None
        except Exception:
            # Native exceptions may contain input details; don't log query content.
            raise RuntimeError('本地日中翻译失败，请检查模型资源或缩小选区。') from None

    def _generate(self, text):
        import numpy as np
        cfg, tokenizer, (encoder, cross, decoder) = self._load()
        for token in ('<bos>', '<eos>', '<pad>', '<unk>'):
            text = text.replace(token, token.replace('<', '＜').replace('>', '＞'))
        ids = tokenizer.encode(text, add_special_tokens=False).ids + [cfg['eos_token_id']]
        if len(ids) > 1024:
            raise TranslationLimitError('日语选区过长，请分段翻译；本次未截断原文。')
        deadline = time.monotonic() + 40
        source = np.array([ids], dtype=np.int64)
        mask = np.ones_like(source)
        hidden = encoder.run(None, {'input_ids': source, 'attention_mask': mask})[0]
        keys, values = cross.run(None, {'encoder_hidden_states': hidden.astype(np.float32)})
        conv = np.zeros((cfg['dec_layers'], 1, cfg['conv_kernel'] - 1, cfg['conv_dim']), dtype=np.float32)
        ssm = np.zeros((cfg['dec_layers'], 1, cfg['n_ssm_heads'], cfg['d_state'], cfg['ssm_head_dim']), dtype=np.float32)
        current = np.full((1, 1), cfg['bos_token_id'], dtype=np.int64)
        cross_mask = mask.astype(bool).reshape(1, 1, 1, -1)
        output = []
        for _ in range(512):
            if time.monotonic() > deadline:
                raise TranslationTimeoutError('本地日中翻译超时，请缩小选区重试。')
            logits, conv, ssm = decoder.run(None, {'dec_token_id': current, 'cross_mask': cross_mask,
                                                  'all_k_enc': keys, 'all_v_enc': values,
                                                  'all_conv_states': conv, 'all_ssm_states': ssm})
            current = np.argmax(logits[:, -1, :], axis=-1)[:, None].astype(np.int64)
            value = int(current[0, 0])
            if value == cfg['eos_token_id']:
                result = tokenizer.decode(output, skip_special_tokens=True).strip()
                if not result:
                    raise TranslationLimitError('本地日中模型未生成译文，请检查原文。')
                return result
            output.append(value)
        raise TranslationLimitError('本次译文过长或未正常结束，请分段重试；未显示截断译文。')
