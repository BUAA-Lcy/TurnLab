"""Measure FP32 agreement on actual devices. No network or timing estimates.

Each stored row has the 64 logits followed by 32 key and 32 value components.
The first five rows come from prefill, the last two from new full forward passes
on the growing greedy history. The device does not see the NumPy predictions.
"""
import argparse
from base64 import b64encode, b64decode
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from . import checkpoint, page_eval, page_task, page_train
from .resume import ATOL, RTOL, VOCAB
from .sdpa import DEVICES, device_name

SCHEMA = 'turnlab/page-device/1'
LAYOUT = ('logits', 'k', 'v')
CASES = page_task.cases()
SHAPE = (len(CASES),7,128)


def capture(model, device):
    import torch

    hardware = device_name(torch,device)
    weights = {k:torch.tensor(v,device=device) for k,v in checkpoint.arrays(model).items()}
    ids = torch.tensor([page_task.prompt(*p) for p in CASES],device=device,dtype=torch.long)
    rows = []
    with torch.inference_mode():
        for i in range(3):
            logits,k,v = page_train.forward(weights,ids)
            if any(a.device != ids.device or a.dtype != torch.float32 for a in (logits,k,v)):
                raise ValueError('设备或精度发生变化')
            kv = [a.permute(0,3,1,2,4).flatten(2) for a in (k,v)]
            all_rows = torch.cat([logits,*kv],dim=2)
            rows.append(all_rows[:, -1:] if i else all_rows)
            ids = torch.cat((ids,logits[:, -1].argmax(-1,keepdim=True)),dim=1)
        values = torch.cat(rows,dim=1).cpu().numpy()
        selected = ids[:,5:].cpu().tolist()
    raw = np.ascontiguousarray(values,dtype='<f4').tobytes()
    return dict(schema=SCHEMA, model=model.checkpoint_sha256, torch=str(torch.__version__),
                numpy=np.__version__, device=device, hardware=hardware, dtype='<f4',
                questions=[list(p) for p in CASES], layout=list(LAYOUT), shape=list(SHAPE),
                selected=selected, data=b64encode(raw).decode('ascii'), sha256=sha256(raw).hexdigest())


def unpack(record, model):
    """Check the identity of the exercise and its bytes before numerical comparison."""
    if (not isinstance(record,dict) or record.get('schema')!=SCHEMA
            or record.get('device') not in DEVICES or record.get('dtype')!='<f4'
            or not model.checkpoint_sha256 or record.get('model')!=model.checkpoint_sha256
            or not all(type(record.get(k)) is str and record[k].strip()
                       for k in ('hardware','torch','numpy','data'))
            or record.get('layout')!=list(LAYOUT) or record.get('shape')!=list(SHAPE)
            or any(type(n) is not int for n in record['shape'])
            or record.get('questions')!=[list(p) for p in CASES]
            or any(type(q) is not int for pair in record['questions'] for q in pair)):
        raise ValueError('记录的模型、题序、类型或形状与本课不符')
    n = int(np.prod(SHAPE))*4
    if len(record['data'])!=4*((n+2)//3):
        raise ValueError('记录长度不符')
    raw = b64decode(record['data'],validate=True)
    if len(raw)!=n or sha256(raw).hexdigest()!=record.get('sha256'):
        raise ValueError('设备记录的长度或摘要错误')
    values = np.frombuffer(raw,dtype='<f4').reshape(SHAPE)
    choices = record.get('selected')
    if (not isinstance(choices,list) or len(choices)!=len(CASES)
            or any(not isinstance(y,list) or len(y)!=3 or
                   any(type(i) is not int or not 0<=i<VOCAB for i in y) for y in choices)):
        raise ValueError('选择记录格式不符')
    return values


def compare(record, model, truth=None):
    """Stop comparing different histories at the first different token.

    All rows through the first different prediction still have identical inputs.
    Preserve a reproducible question, prefix and coordinate for every first failure.
    """
    actual = unpack(record,model)
    if truth is None:
        truth = page_eval.reference(model,CASES)
    if truth.shape != SHAPE or not np.isfinite(truth).all():
        raise ValueError('参照记录错误')
    if not np.isfinite(actual).all():
        raise ValueError('设备结果含非有限数值')
    chosen = np.asarray(record['selected'])
    device_max = actual[:,4:,:VOCAB].argmax(axis=2)
    if not np.array_equal(chosen,device_max):
        raise ValueError('设备选择与所记录分数的最大项不一致')
    diff = chosen != truth[:,4:,:VOCAB].argmax(axis=2)
    # A mismatch on step s means the following position (5+s) has a different input.
    mask = np.ones(SHAPE[:2],dtype=bool)
    mask[:,5:] = np.cumsum(diff[:,:-1],axis=1)==0
    counts = dict(rows=int(mask.sum()),components=int(mask.sum())*SHAPE[2],
                  tokens=int(mask[:,4:].sum()))
    err = np.abs(actual.astype(np.float64)-truth)
    wrong = (err>ATOL+RTOL*np.abs(truth.astype(np.float64))) & mask[:,:,None]
    max_abs = {key:float(err[mask][:,a:b].max()) for key,a,b in
               (('logits',0,64),('k',64,96),('v',96,128))}
    def location(i,j):
        p,x = CASES[i]
        return dict(page=p,pos=x,row=j,inputs=[*page_task.prompt(p,x),*record['selected'][i][:max(0,j-4)]][:j+1])
    first_value = first_token = None
    if wrong.any():
        i,j,k = map(int,np.argwhere(wrong)[0])
        first_value = dict(**location(i,j),component=k,expected=float(truth[i,j,k]),actual=float(actual[i,j,k]))
    if diff.any():
        i,j = map(int,np.argwhere(diff)[0])
        first_token = dict(**location(i,j+4),step=j,expected=int(truth[i,j+4,:64].argmax()),actual=int(chosen[i,j]))
    return dict(device=record['device'],hardware=record['hardware'],model=record['model'],
                **counts,max_abs=max_abs,atol=ATOL,rtol=RTOL,first_value=first_value,
                first_token=first_token,passed=first_value is None and first_token is None)


def check_archives():
    model = checkpoint.load()
    reference = page_eval.reference(model,CASES)
    for device in ('cpu','mps'):
        record = json.loads((checkpoint.EXAMPLE/f'{device}.json').read_text(encoding='utf8'))
        result = compare(record,model,reference)
        if result['device']!=device or not result['passed']:
            raise ValueError(result)
        print(f"Verified {result['components']:,} {device} FP32 components and {result['tokens']} choices.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--device',choices=DEVICES)
    mode.add_argument('--read',type=Path)
    mode.add_argument('--check',action='store_true')
    parser.add_argument('--weights',type=Path,default=checkpoint.BUNDLED)
    parser.add_argument('--out',type=Path)
    args = parser.parse_args()
    if (args.check and args.weights!=checkpoint.BUNDLED) or (args.out and not args.device):
        parser.error('核对随书数据时请用默认权重，只有执行设备实验时才能写入新记录')
    try:
        if args.check:
            return check_archives()
        if args.out and args.out.exists():
            raise FileExistsError('输出文件已存在，请另选路径')
        model = checkpoint.load(args.weights)
        record = capture(model,args.device) if args.device else json.loads(args.read.read_text(encoding='utf8'))
        # Retain the raw inputs and observations even on a numerical disagreement.
        if args.out:
            args.out.parent.mkdir(parents=True,exist_ok=True)
            with args.out.open('x',encoding='utf8') as f:
                json.dump(record,f,ensure_ascii=False,allow_nan=False,separators=(',',':'))
                f.write('\n')
        result = compare(record,model)
        print(json.dumps(result,allow_nan=False,ensure_ascii=False,indent=2))
        if not result['passed']:
            raise SystemExit(1)
    except (ValueError,ImportError,RuntimeError,OSError,TypeError,OverflowError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
