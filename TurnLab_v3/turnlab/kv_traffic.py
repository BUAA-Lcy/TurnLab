"""第 17 课。按单查询分页 GQA 的源码统计有效元素，独立列出存储与请求。

python -m turnlab.kv_traffic --length 513 --kv-heads 2
python -m turnlab.kv_traffic --length 513 --kv-heads 8 --check

只按源程序中有效的逻辑下标计数。无法由此推断实际的显存接口流量。
"""
import argparse
import json


def account(length=513, heads=8, kv_heads=2, dim=64, page=32):
    """Two bytes per Q/K/V element, four per Y element and table entry.

    Each query-head program logically reads its own query, all page IDs, and
    the unmasked K/V elements of its group, then stores one FP32 output row.
    """
    if any(type(x) is not int or x < 1 for x in (length, heads, kv_heads, dim, page)):
        raise ValueError('长度、头数、维数与页长须为正整数')
    if heads % kv_heads:
        raise ValueError('查询头数须为键值头数的整数倍')
    group = heads // kv_heads
    pages = (length + page - 1) // page
    slot = 2 * kv_heads * dim * 2
    valid, allocated = length * slot, pages * page * slot
    kv = valid * group
    query, table, output = heads * dim * 2, pages * 4, heads * dim * 4
    return dict(length=length, heads=heads, kv_heads=kv_heads, dim=dim, page=page,
                pages=pages, tail=pages * page - length, group=group,
                valid_bytes=valid, allocated_bytes=allocated, kv_requests=kv,
                query_bytes=query, table_bytes=table, table_requests=heads * table,
                output_bytes=output, requests=query + kv + heads * table + output,
                once=query + valid + table + output, work=4 * heads * length * dim)


def check_layout(values):
    """Replicate input storage with NumPy. Cross-check the book's actual page mapping."""
    import numpy as np
    from types import SimpleNamespace
    from .attention import inputs, PagedKV, check_config, reference, ATOL, RTOL

    shape = {k: values[k] for k in ('length', 'heads', 'kv_heads', 'dim', 'page')}
    check_config(SimpleNamespace(**shape, seed=7, block=1, repeat=1))
    page = shape.pop('page')
    q, k, v = (x.astype(np.float16) for x in inputs(**shape))
    # PagedKV.pack builds FP32 staging pages. The GPU lesson then converts
    # its K/V tensors to FP16, so verify the converted pages, not the staging buffer.
    packed = PagedKV.pack(k, v, page, seed=7, shuffle=True)
    cache = PagedKV(packed.k.astype(np.float16), packed.v.astype(np.float16),
                    packed.table, packed.length)
    del packed
    storage = cache.storage()
    y = cache.decode(q)
    ref = reference(q, k, v)
    np.testing.assert_allclose(y, ref, atol=ATOL, rtol=RTOL)
    measured = dict(query_bytes=q.nbytes, valid_bytes=k.nbytes + v.nbytes,
                    allocated_bytes=cache.k.nbytes + cache.v.nbytes,
                    output_bytes=y.nbytes, table_bytes=cache.table.nbytes,
                    pages=storage['pages'], tail=storage['tail_tokens'])
    if not all(values[key] == n for key, n in measured.items()):
        raise AssertionError((values, measured))
    return dict(checked=int(y.size), max_abs=float(np.max(np.abs(y-ref))),
                last_physical_page=int(cache.table[-1]))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    for key, default in [('length', 513), ('heads', 8), ('kv-heads', 2), ('dim', 64), ('page', 32)]:
        ap.add_argument('--'+key, type=int, default=default)
    ap.add_argument('--json', action='store_true')
    ap.add_argument('--check', action='store_true', help='用 NumPy 核对数据布局和注意力结果')
    args = vars(ap.parse_args())
    check, raw = args.pop('check'), args.pop('json')
    try:
        a = account(**args)
        if check:
            a['layout'] = check_layout(a)
    except (ValueError, ImportError) as exc:
        ap.error(str(exc))
    if raw:
        print(json.dumps(a, ensure_ascii=False, allow_nan=False, indent=2))
        return
    print(f"共 {a['pages']} 页，末页空槽 {a['tail']} 个。每 {a['group']} 个查询头共用一个键值头。")
    print(f"K/V　有效 {a['valid_bytes']} B，分配 {a['allocated_bytes']} B，按查询头分别请求 {a['kv_requests']} B。")
    print(f"页表　有效 {a['table_bytes']} B，按查询头分别请求 {a['table_requests']} B。")
    print(f"查询读入 {a['query_bytes']} B，结果写出 {a['output_bytes']} B。")
    print(f"假设各有效元素只读写一次共 {a['once']} B。按各程序的有效下标分别计数共 {a['requests']} B。")
    print(f"两项主要乘加共 {a['work']} FLOP。未计归一化、补齐与其他操作，未测量显存流量。")
    if check:
        result = a['layout']
        print(f"NumPy 核对 {result['checked']} 个输出，最大绝对差 {result['max_abs']:.4g}，末页物理页号 {result['last_physical_page']}。")


if __name__ == '__main__':
    main()
