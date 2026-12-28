"""The fixed TurnLab two-layer model. Only raw FP32 tensors enter this checkpoint.

Archive format: one uncompressed little-endian NPY v1.0 array per name, in
a ZIP (.npz). No object arrays, model code, tokenizer, optimizer, or KV state.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from tokenize import TokenError
from zipfile import BadZipFile, ZipFile, ZIP_STORED

import numpy as np

from .resume import Decoder, D, HKV, LAYERS, VOCAB, WIDTH

EXAMPLE = Path(__file__).resolve().parents[1] / 'examples' / 'page_model'
BUNDLED = EXAMPLE / 'model.npz'
LAYER = dict(wq=(WIDTH,WIDTH), wk=(WIDTH,HKV*D), wv=(WIDTH,HKV*D),
             wo=(WIDTH,WIDTH), up=(WIDTH,2*WIDTH), down=(2*WIDTH,WIDTH))
SHAPES = {'embedding':(VOCAB,WIDTH),
          **{f'layers.{i}.{key}':shape for i in range(LAYERS) for key,shape in LAYER.items()},
          'output':(WIDTH,VOCAB)}
TOTAL = sum(r*c for r,c in SHAPES.values())
LIMIT = 128*1024


def arrays(decoder):
    weights = {'embedding':decoder.embedding}
    for i, block in enumerate(decoder.weights):
        for key, value in zip(LAYER, block, strict=True):
            weights[f'layers.{i}.{key}'] = value
    weights['output'] = decoder.output
    return weights


def validate(weights):
    if not isinstance(weights, dict) or set(weights) != set(SHAPES):
        raise ValueError('须按指定名称提供全部 14 个张量')
    for key, expected in SHAPES.items():
        x = weights[key]
        if (not isinstance(x, np.ndarray) or x.shape != expected or x.dtype != np.float32
                or not np.isfinite(x).all()):
            raise ValueError(f'{key} 应为 {expected} 且各项均为有限 FP32 数值')


def save(path, weights):
    validate(weights)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # A fixed order also makes a repeat run on this installation byte-comparable.
    values = {name:np.ascontiguousarray(weights[name], dtype='<f4') for name in SHAPES}
    with path.open('xb') as f:
        np.savez(f, **values)


def _read(raw):
    with ZipFile(BytesIO(raw)) as z:
        members = z.infolist()
        if len(members) != len(SHAPES) or set(z.namelist()) != {k+'.npy' for k in SHAPES}:
            raise ValueError('参数名缺失、重复或不在约定的清单中')
        weights = {}
        for item in members:
            name = item.filename[:-4]
            rows, cols = SHAPES[name]
            size = rows*cols*4
            if item.compress_type != ZIP_STORED or item.file_size > size+1024:
                raise ValueError(f'{name} 仅允许本课的未压缩数组')
            stream = BytesIO(z.read(item))
            if np.lib.format.read_magic(stream) != (1,0):
                raise ValueError('只支持 NPY v1.0')
            shape, fortran, dtype = np.lib.format.read_array_header_1_0(stream, max_header_size=1024)
            payload = stream.read()
            if shape != (rows,cols) or fortran or dtype != np.dtype('<f4') or len(payload) != size:
                raise ValueError(f'{name} 的形状、存储次序、精度或长度错误')
            # Layout and length are checked before interpreting any payload.
            weights[name] = np.frombuffer(payload, '<f4').reshape(rows,cols).astype(np.float32, copy=False)
    validate(weights)
    return weights


def load(path=BUNDLED, *, expected_sha256=None):
    with Path(path).open('rb') as stream:
        raw = stream.read(LIMIT+1)
    if len(raw) > LIMIT:
        raise ValueError('文件超出本课模型的大小上限')
    digest = sha256(raw).hexdigest()
    if expected_sha256 is not None and expected_sha256 != digest:
        raise ValueError('文件与指定的 SHA-256 摘要不一致')
    try:
        values = _read(raw)
    except (EOFError, TokenError, BadZipFile, RuntimeError, OverflowError, SyntaxError, TypeError) as e:
        raise ValueError('模型参数文件损坏或格式错误') from e
    for tensor in values.values():
        tensor.flags.writeable = False
    layers = tuple(tuple(values[f'layers.{i}.{key}'] for key in LAYER) for i in range(LAYERS))
    return Decoder._loaded(values['embedding'], layers, values['output'], digest)

