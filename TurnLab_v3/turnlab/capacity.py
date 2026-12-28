"""One device, dense weights, uniform self-attention layers. GiB = 2**30 bytes."""
import argparse
import json
import math
from .common import save


def budget(params_b=27, bits=4, card=24, reserve=4, layers=32, kv_heads=8,
           dim=128, kv_bytes=2, context=8192, page=16, overhead=8):
    if not all(math.isfinite(v) and v>0 for v in (params_b,bits,card,layers,kv_heads,
                                               dim,kv_bytes,context,page)):
        raise ValueError("all dimensions and capacities must be positive")
    if not all(math.isfinite(v) and v>=0 for v in (reserve,overhead)):
        raise ValueError("invalid reserve/overhead")
    weights=params_b*1e9*bits/8*(1+overhead/100)/2**30
    per_token=2*layers*kv_heads*dim*kv_bytes
    slots=math.ceil(context/page)*page
    gib=slots*per_token/2**30
    free=card-weights-reserve
    return dict(weights_gib=weights, bytes_per_token=per_token, slots=slots,
                per_request_gib=gib, kv_space_gib=free,
                max_full_requests=max(0,math.floor(free/gib)))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    for opt, value in (("params-b",27.),("bits",4.),("card",24.),("reserve",4.),
                       ("layers",32),("kv-heads",8),("dim",128),("kv-bytes",2),
                       ("context",8192),("page",16),("overhead",8.)):
        p.add_argument("--"+opt, type=type(value), default=value)
    p.add_argument("--out")
    args=vars(p.parse_args())
    path=args.pop("out")
    result={"assumptions":args,"estimate":budget(**args)}
    print(json.dumps(result,indent=2))
    if path:
        save(path,result)

