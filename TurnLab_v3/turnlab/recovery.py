"""自学书 §7.2、§27.7 的单请求恢复代价模型。仅做条件推算，不调用设备。"""
import argparse
import math


def prefix_bytes(tokens=8192, *, layers=32, kv_heads=8, dim=128, kv_bytes=2, page=16):
    """Count a known reusable prefix, separating valid data and reserved slots."""
    if any(type(x) is not int or x <= 0 for x in (tokens, layers, kv_heads, dim, kv_bytes, page)):
        raise ValueError("可复用长度、层数、KV 头数、头维、元素字节数和页长必须为正整数")
    per_layer = 2 * kv_heads * dim * kv_bytes
    per_token = layers * per_layer
    pages = (tokens + page - 1) // page
    return dict(layer_token_bytes=per_layer, token_bytes=per_token, pages=pages,
                tail_slots=pages * page - tokens, valid_bytes=per_token * tokens,
                allocated_bytes=pages * page * per_token)


def costs(a_ms, b_ms, gib, bw, prefill_ms, *, space=True, overlap=False):
    """Ready time in ms for each feasible route. Only the copy can overlap B's queue."""
    if any(type(x) not in (float, int) or not math.isfinite(x) or x < 0
           for x in (a_ms, b_ms, gib, bw, prefill_ms)):
        raise ValueError("排队时间、迁移量、有效带宽和重算时间必须是非负有限数")
    if type(space) is not bool or type(overlap) is not bool:
        raise ValueError("space 和 overlap 必须是布尔值")
    # Insertion order is the book's tie breaker: local, recompute, move.
    options = {"local": a_ms}
    if space:
        options["recompute"] = b_ms + prefill_ms
        if bw > 0:
            transfer = 8 + 1000 * gib / bw
            options["move"] = max(b_ms, transfer) if overlap else b_ms + transfer
    return options


def resume(a_ms, b_ms, gib, bw, prefill_ms, *, space=True, overlap=False):
    """Same interface and tie breaking as the reference function in §27.7."""
    options = costs(a_ms, b_ms, gib, bw, prefill_ms, space=space, overlap=overlap)
    best = min(options, key=options.get)
    return best, options[best]


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.ArgumentDefaultsHelpFormatter)
    for name, default, label in (("tokens", 8192, "已验证可复用的前缀词元数"),
                                 ("page", 16, "每页位置数"), ("layers", 32, "模型层数"),
                                 ("kv-heads", 8, "每层 KV 头数"), ("dim", 128, "每头维度"),
                                 ("kv-bytes", 2, "每个 KV 元素的字节数"),
                                 ("a-ms", 90., "A 排队毫秒数"), ("b-ms", 20., "B 排队毫秒数"),
                                 ("bw", 25., "独占有效带宽 GiB/s，零表示禁用迁移"),
                                 ("prefill-ms", 65., "B 重算所选前缀的毫秒数，不随长度自动变化")):
        parser.add_argument("--" + name, type=type(default), default=default, help=label)
    parser.add_argument("--whole-pages", action="store_true",
                        help="按物理整页传输，尾页空槽须已清零。默认只传有效数据")
    a = parser.parse_args()
    try:
        size = prefix_bytes(a.tokens, layers=a.layers, kv_heads=a.kv_heads, dim=a.dim,
                            kv_bytes=a.kv_bytes, page=a.page)
        payload = size["allocated_bytes" if a.whole_pages else "valid_bytes"]
        gib = payload / 2**30
        rows = []
        for label, bw, flags in (("独占串行", a.bw, {}), ("允许重叠", a.bw, {"overlap": True}),
                                 ("两路均分", a.bw / 2, {}), ("B 无空间", a.bw, {"space": False})):
            options = costs(a.a_ms, a.b_ms, gib, bw, a.prefill_ms, **flags)
            best = min(options, key=options.get)
            rows.append((label, options, best))
    except (ValueError, OverflowError) as exc:
        parser.error(str(exc))

    print("条件推算，单位 ms。终点为可以处理新增内容的时刻。")
    print(f"每位置单层 {size['layer_token_bytes']} B，全部 {a.layers} 层 {size['token_bytes']} B。")
    print(f"{a.tokens} 个可复用位置，{size['pages']} 页，空槽 {size['tail_slots']}。"
          f"有效 {size['valid_bytes']} B，分配 {size['allocated_bytes']} B。")
    print(f"若迁移，每请求传 {payload} B（{gib:.8g} GiB），另需准备与登记 8 ms。")
    print(f"A 排队 {a.a_ms:g} ms，B 排队 {a.b_ms:g} ms，独占 {a.bw:g} GiB/s。"
          f"假定 B 重算该前缀需 {a.prefill_ms:g} ms，未按长度拟合。")
    for label, options, best in rows:
        entries = [f"{k}={options[k]:.9g}" if k in options else f"{k}=不可用"
                   for k in ("local", "recompute", "move")]
        print(f"{label}　{'  '.join(entries)}　→ {best} {options[best]:.9g} ms")


if __name__ == "__main__":
    main()
