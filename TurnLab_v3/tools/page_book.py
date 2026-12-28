"""Build the weights lesson without adding a scientific runtime to the HTML build."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from turnlab.common import read
from turnlab.page_task import cases

ROOT = Path(__file__).resolve().parents[1]
DIR = ROOT/'examples/page_model'


def material():
    metadata = read(DIR/'training.json')
    path = DIR/'model.npz'
    if (metadata.get('schema')!='turnlab/page-training/1'
            or metadata.get('sha256')!=sha256(path.read_bytes()).hexdigest()
            or metadata.get('train_pairs')!=[list(p) for p in cases('train')]
            or metadata.get('loss_rows')!=[4,5,6]):
        raise ValueError('请核对训练记录、题目划分和模型文件')
    # Keep only the raw little-endian FP32 payload. The official checkpoint
    # loader validates the archive in make verify. No weights are fetched at runtime.
    blobs = {}
    with ZipFile(path) as archive:
        for name in archive.namelist():
            data = archive.read(name)
            start = 10+int.from_bytes(data[8:10],'little')
            if (not name.endswith('.npy') or not data.startswith(b'\x93NUMPY\x01\x00')
                    or b"'<f4'" not in data[10:start] or start>=len(data)):
                raise ValueError('请使用本课导出的 NPY 1.0、小端 FP32 权重')
            blobs[name[:-4]] = b64encode(data[start:]).decode('ascii')
    if len(blobs)!=14:
        raise ValueError('参数清单不完整')
    return dict(blobs=blobs,curve=metadata['curve'],digest=metadata['sha256'],
                test=[list(x) for x in cases('test')])

