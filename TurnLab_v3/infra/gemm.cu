// C = AB。三个矩阵按行连续存放，A[M,K]、B[K,N] 为 FP16，C[M,N] 为 FP32。
// nvcc -O3 -std=c++17 -arch=native -shared -Xcompiler=-fPIC gemm.cu -lcublas -o gemm.so
// c++ -O2 -std=c++17 -x c++ -DTURNLAB_HOST_ONLY gemm.cu -o gemm-host
// 主机程序接收 M N K，只核对前三种算法的下标、补零和累加结果。
#include <cstdint>
#include <cstdio>

#ifdef TURNLAB_HOST_ONLY
#include <charconv>
#include <cstring>
#include <exception>
#include <limits>
#include <random>
#include <vector>
#define LANE inline
using Input = float;  // 主机输入仅取小整数，无须模拟半精度的舍入。
LANE float value(Input x) { return x; }
LANE Input zero() { return 0.0f; }
#else
#include <cuda_runtime.h>
#include <cuda_fp16.h>
#include <mma.h>
#include <cublas_v2.h>
#define LANE __device__ __forceinline__
using Input = __half;
LANE float value(Input x) { return __half2float(x); }
LANE Input zero() { return __float2half(0.0f); }
#endif

namespace {
constexpr int side = 16;
constexpr int area = side * side;

bool valid(int m, int n, int k) {
    return 1 <= m && m <= 4096 && 1 <= n && n <= 4096 && 1 <= k && k <= 4096;
}

struct Product {
    int M, N, K;
    const Input* A;
    const Input* B;
    float* C;
};

struct Corner {
    int row, col;  // 当前输出小方块左上角在 C 中的行、列号。
};

// 方法 0。每个线程沿 A 的一行和 B 的一列求点积。
LANE void direct_lane(Product p, Corner origin, int tx, int ty) {
    const int i = origin.row + ty;
    const int j = origin.col + tx;
    if (i >= p.M || j >= p.N) return;
    float sum = 0.0f;
    for (int k = 0; k < p.K; ++k)
        sum += value(p.A[i * p.K + k]) * value(p.B[k * p.N + j]);
    p.C[i * p.N + j] = sum;
}

// 从第 k0 项开始，取 A 的 16 列、B 的 16 行。两块各有独立的边界。
// 无论是否越界，每次都给两个槽赋值，以免上一轮的数据留在尾块中。
LANE void load_pair(Product p, Corner origin, int k0, int y, int x, Input* tile_a, Input* tile_b) {
    const int i = origin.row + y;
    const int j = origin.col + x;
    const int pos = y * side + x;
    tile_a[pos] = (i < p.M && k0 + x < p.K) ? p.A[i * p.K + k0 + x] : zero();
    tile_b[pos] = (k0 + y < p.K && j < p.N) ? p.B[(k0 + y) * p.N + j] : zero();
}

// 方法 1 和 2 共用同一组下标。W 为每个线程在每个方向负责的元素数。
// W = 1 时线程块为 16 × 16。W = 2 时为 8 × 8，行号为 ty 和 ty + 8，
// 列号为 tx 和 tx + 8。每个线程从 A、B 各搬入 W × W 个元素。
template<int W>
struct Sums {
    float item[W][W];
};

template<int W>
LANE void load_lane(Product p, Corner origin, int k0, int tx, int ty, Input* tile_a, Input* tile_b) {
    constexpr int step = side / W;
    for (int u = 0; u < W; ++u)
        for (int v = 0; v < W; ++v)
            load_pair(p, origin, k0, ty + u * step, tx + v * step, tile_a, tile_b);
}

template<int W>
LANE void accumulate(Sums<W>& sum, int tx, int ty, const Input* tile_a, const Input* tile_b) {
    constexpr int step = side / W;
    for (int k = 0; k < side; ++k) {
        float left[W], right[W];
        for (int u = 0; u < W; ++u)
            left[u] = value(tile_a[(ty + u * step) * side + k]);
        for (int v = 0; v < W; ++v)
            right[v] = value(tile_b[k * side + tx + v * step]);

        // W = 2 时，两行各取一个数，两列也各取一个数，组成四个乘积。
        for (int u = 0; u < W; ++u)
            for (int v = 0; v < W; ++v)
                sum.item[u][v] += left[u] * right[v];
    }
}

template<int W>
LANE void store_lane(Product p, Corner origin, int tx, int ty, const Sums<W>& sum) {
    constexpr int step = side / W;
    for (int u = 0; u < W; ++u) {
        const int i = origin.row + ty + u * step;
        for (int v = 0; v < W; ++v) {
            const int j = origin.col + tx + v * step;
            if (i < p.M && j < p.N) p.C[i * p.N + j] = sum.item[u][v];
        }
    }
}

#ifdef TURNLAB_HOST_ONLY

// 同一块内先完成所有线程的搬入，再完成所有线程的累加，最后统一写出。
template<int W>
void host_block(Product p, Corner origin) {
    constexpr int threads = side / W;
    Sums<W> sum[threads][threads]{};
    Input tile_a[area], tile_b[area];
    for (int k0 = 0; k0 < p.K; k0 += side) {
        for (int y = 0; y < threads; ++y)
            for (int x = 0; x < threads; ++x)
                load_lane<W>(p, origin, k0, x, y, tile_a, tile_b);
        for (int y = 0; y < threads; ++y)
            for (int x = 0; x < threads; ++x)
                accumulate(sum[y][x], x, y, tile_a, tile_b);
    }
    for (int y = 0; y < threads; ++y)
        for (int x = 0; x < threads; ++x)
            store_lane(p, origin, x, y, sum[y][x]);
}

int integer(const char* text) {
    int x = 0;
    const char* end = text + std::strlen(text);
    auto r = std::from_chars(text, end, x);
    return (r.ec == std::errc{} && r.ptr == end) ? x : 0;
}

int verify(int m, int n, int k) {
    std::vector<Input> A(m * k), B(k * n);
    std::mt19937 rng(3208);
    for (auto& x : A) x = float(int(rng() % 7) - 3);
    for (auto& x : B) x = float(int(rng() % 7) - 3);

    // 独立参考值。按 A 的一行中各系数依次累加 B 的相应行。
    // 每个部分和的绝对值不超过 9 × 4096，FP32 可以精确表示。
    std::vector<int> ref(m * n, 0);
    for (int i = 0; i < m; ++i)
        for (int s = 0; s < k; ++s)
            for (int j = 0; j < n; ++j)
                ref[i * n + j] += int(A[i * k + s]) * int(B[s * n + j]);

    const char* names[] = {"direct", "shared", "register"};
    for (int method = 0; method < 3; ++method) {
        std::vector<float> C(m * n, std::numeric_limits<float>::quiet_NaN());
        Product p{m, n, k, A.data(), B.data(), C.data()};
        for (int i = 0; i < m; i += side) {
            for (int j = 0; j < n; j += side) {
                if (method == 0) {
                    for (int y = 0; y < side; ++y)
                        for (int x = 0; x < side; ++x)
                            direct_lane(p, {i, j}, x, y);
                } else if (method == 1) {
                    host_block<1>(p, {i, j});
                } else {
                    host_block<2>(p, {i, j});
                }
            }
        }
        for (int t = 0; t < m * n; ++t) {
            if (C[t] != float(ref[t])) {
                std::fprintf(stderr, "%s mismatch at C[%d][%d]: %g != %d\n",
                             names[method], t / n, t % n, double(C[t]), ref[t]);
                return 1;
            }
        }
    }
    std::printf("{\"backend\":\"host\",\"m\":%d,\"n\":%d,\"k\":%d,"
                "\"checks\":{\"direct\":%d,\"shared\":%d,\"register\":%d}}\n",
                m, n, k, m * n, m * n, m * n);
    return 0;
}
}  // namespace

int main(int argc, char** argv) {
    const int m = argc == 4 ? integer(argv[1]) : 0;
    const int n = argc == 4 ? integer(argv[2]) : 0;
    const int k = argc == 4 ? integer(argv[3]) : 0;
    if (!valid(m, n, k) || std::int64_t(m) * n * k > (1LL << 27)) {
        std::fprintf(stderr, "Expected M N K in 1..4096 with M*N*K <= 2^27\n");
        return 2;
    }
    try {
        return verify(m, n, k);
    } catch (const std::exception& e) {
        std::fprintf(stderr, "%s\n", e.what());
        return 1;
    }
}

#else

LANE Corner corner() {
    return {int(blockIdx.y) * side, int(blockIdx.x) * side};
}

__global__ void direct(Product p) {
    direct_lane(p, corner(), threadIdx.x, threadIdx.y);
}

template<int W>
__global__ void tiled(Product p) {
    __shared__ Input tile_a[area], tile_b[area];
    const int tx = threadIdx.x;
    const int ty = threadIdx.y;
    const Corner origin = corner();
    Sums<W> sum{};
    for (int k0 = 0; k0 < p.K; k0 += side) {
        load_lane<W>(p, origin, k0, tx, ty, tile_a, tile_b);
        __syncthreads();  // 全块搬入完毕，才可读取其他线程搬来的数。
        accumulate(sum, tx, ty, tile_a, tile_b);
        __syncthreads();  // 全块使用完毕，才可用下一对小方块覆盖。
    }
    store_lane(p, origin, tx, ty, sum);
}

// 方法 3。一个线程块只有一束。整束共同完成 16 × 16 × 16 的乘加。
// 各共享数组首地址按 32 字节对齐，行跨度均为 16 个元素。
__global__ void warp_tile(Product p) {
    namespace wmma = nvcuda::wmma;
    __shared__ __align__(32) Input tile_a[area];
    __shared__ __align__(32) Input tile_b[area];
    __shared__ __align__(32) float out[area];
    const int lane = threadIdx.x;
    const Corner origin = corner();
    wmma::fragment<wmma::matrix_a, 16, 16, 16, Input, wmma::row_major> left;
    wmma::fragment<wmma::matrix_b, 16, 16, 16, Input, wmma::row_major> right;
    wmma::fragment<wmma::accumulator, 16, 16, 16, float> sum;
    wmma::fill_fragment(sum, 0.0f);
    for (int k0 = 0; k0 < p.K; k0 += side) {
        for (int t = lane; t < area; t += 32)
            load_pair(p, origin, k0, t / side, t % side, tile_a, tile_b);
        __syncwarp();
        wmma::load_matrix_sync(left, tile_a, side);
        wmma::load_matrix_sync(right, tile_b, side);
        wmma::mma_sync(sum, left, right, sum);
        __syncwarp();
    }

    // 整束先写出完整的临时结果，再逐项判断全局坐标是否有效。
    wmma::store_matrix_sync(out, sum, side, wmma::mem_row_major);
    __syncwarp();
    for (int t = lane; t < area; t += 32) {
        const int i = origin.row + t / side;
        const int j = origin.col + t % side;
        if (i < p.M && j < p.N) p.C[i * p.N + j] = out[t];
    }
}

// 一次串行实验只创建一个句柄。所有调用使用初始化时选定的设备和流。
// 张量的创建、生命周期、事件计时和异步错误检查由调用端负责。
cublasHandle_t handle = nullptr;
cudaStream_t active_stream = nullptr;
char last_error[320]{};

int fail(const char* message) {
    std::snprintf(last_error, sizeof last_error, "%s", message);
    return 1;
}

int check_blas(cublasStatus_t status, const char* operation) {
    if (status == CUBLAS_STATUS_SUCCESS) return 0;
    std::snprintf(last_error, sizeof last_error, "%s: cuBLAS status %d", operation, int(status));
    return 2;
}

// 方法 4。cuBLAS 依列存放。把行主序的 B、A 看作列主序的 Bᵀ、Aᵀ，
// 按 Cᵀ = BᵀAᵀ 计算，三个列跨度分别为 N、K、N 个元素。
int blas(Product p) {
    const float alpha = 1.0f, beta = 0.0f;
    return check_blas(cublasGemmEx(handle, CUBLAS_OP_N, CUBLAS_OP_N, p.N, p.M, p.K,
                                   &alpha, p.B, CUDA_R_16F, p.N, p.A, CUDA_R_16F, p.K,
                                   &beta, p.C, CUDA_R_32F, p.N,
                                   CUBLAS_COMPUTE_32F, CUBLAS_GEMM_DEFAULT), "cublasGemmEx");
}
}  // namespace

extern "C" const char* turnlab_error() { return last_error; }

extern "C" int turnlab_init(void* stream) {
    last_error[0] = '\0';
    if (handle) return fail("turnlab_init: close the previous handle first");
    cublasHandle_t created = nullptr;
    if (check_blas(cublasCreate(&created), "cublasCreate")) return 2;
    const auto s = static_cast<cudaStream_t>(stream);
    if (check_blas(cublasSetStream(created, s), "cublasSetStream")) {
        cublasDestroy(created);
        return 2;
    }
    handle = created;
    active_stream = s;
    return 0;
}

extern "C" int turnlab_cublas_version() {
    last_error[0] = '\0';
    if (!handle) {
        fail("turnlab_cublas_version: call turnlab_init first");
        return 0;
    }
    int version = 0;
    if (check_blas(cublasGetVersion(handle, &version), "cublasGetVersion")) return 0;
    return version;
}

extern "C" int turnlab_launch(int method, int M, int N, int K, const void* A,
                              const void* B, void* C, void* stream) {
    last_error[0] = '\0';
    if (!handle) return fail("turnlab_launch: call turnlab_init first");
    if (stream != active_stream) return fail("turnlab_launch: stream changed");
    if (!valid(M, N, K)) return fail("turnlab_launch: expected M, N, K in 1..4096");
    if (!A || !B || !C || A == C || B == C)
        return fail("turnlab_launch: expected valid inputs and separate output");
    Product p{M, N, K, static_cast<const Input*>(A), static_cast<const Input*>(B),
              static_cast<float*>(C)};
    const dim3 grid((N + side - 1) / side, (M + side - 1) / side);
    switch (method) {
        case 0: direct<<<grid, dim3(16, 16), 0, active_stream>>>(p); break;
        case 1: tiled<1><<<grid, dim3(16, 16), 0, active_stream>>>(p); break;
        case 2: tiled<2><<<grid, dim3(8, 8), 0, active_stream>>>(p); break;
        case 3: warp_tile<<<grid, 32, 0, active_stream>>>(p); break;
        case 4: return blas(p);
        default: return fail("turnlab_launch: unknown method");
    }
    const auto status = cudaGetLastError();
    if (status == cudaSuccess) return 0;
    std::snprintf(last_error, sizeof last_error, "CUDA launch: %s", cudaGetErrorString(status));
    return 3;
}

extern "C" int turnlab_close() {
    last_error[0] = '\0';
    if (!handle) return 0;
    cublasHandle_t old = handle;
    handle = nullptr;
    active_stream = nullptr;
    return check_blas(cublasDestroy(old), "cublasDestroy");
}

#endif
