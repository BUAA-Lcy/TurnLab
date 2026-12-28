// 矩形矩阵的异地转置。输入为 rows × cols，输出为 cols × rows，均按行存放。
// nvcc -O3 -std=c++17 -arch=native transpose.cu -o transpose
// c++ -O2 -std=c++17 -x c++ -DTURNLAB_HOST_ONLY transpose.cu -o transpose-host
// 两种程序均接收 ROWS COLS REPEAT INNER。主机版只检验下标和结果。
#include <array>
#include <charconv>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <iomanip>
#include <iostream>
#include <limits>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

#ifdef TURNLAB_HOST_ONLY
#define LANE_FN inline
#else
#include <cuda_runtime.h>
#define LANE_FN __device__ __forceinline__
#endif

constexpr int side = 32;
constexpr int block_rows = 8;
constexpr const char* names[] = {"direct", "tile32", "tile33"};
// 每六轮中，每种方法在第一、第二、第三位各出现两次。
constexpr int order[6][3] = {{0, 1, 2}, {0, 2, 1}, {1, 0, 2},
                             {1, 2, 0}, {2, 0, 1}, {2, 1, 0}};

struct Shape {
    int rows, cols;
    int grid_x() const { return (cols + side - 1) / side; }
    int grid_y() const { return (rows + side - 1) / side; }
    int size() const { return rows * cols; }
};

struct Thread {
    int bx, by;  // 输入分块的列号、行号
    int lane, w; // 块内的 x、y 坐标
};

// 每个线程处理四行。相邻线程读取同一行，写入时相隔 rows 个元素。
LANE_FN void direct_lane(Thread t, Shape s, const float* input, float* output) {
    const int col = t.bx * side + t.lane;
    for (int k = 0; k < 4; ++k) {
        const int row = t.by * side + t.w + block_rows * k;
        if (row < s.rows && col < s.cols)
            output[col * s.rows + row] = input[row * s.cols + col];
    }
}

// pitch 表示共享数组中相邻两行起点的距离，单位为 FP32 元素。
template<int pitch>
LANE_FN void read_tile(Thread t, Shape s, const float* input, float tile[][pitch]) {
    const int col = t.bx * side + t.lane;
    for (int k = 0; k < 4; ++k) {
        const int r = t.w + block_rows * k;
        const int row = t.by * side + r;
        if (row < s.rows && col < s.cols)
            tile[r][t.lane] = input[row * s.cols + col];
    }
}

template<int pitch>
LANE_FN void write_tile(Thread t, Shape s, const float tile[][pitch], float* output) {
    const int out_col = t.by * side + t.lane;
    for (int k = 0; k < 4; ++k) {
        const int r = t.w + block_rows * k;
        const int out_row = t.bx * side + r;
        // 输出的行数、列数已互换。此条件也保证读取的共享槽已被写入。
        if (out_row < s.cols && out_col < s.rows)
            output[out_row * s.rows + out_col] = tile[t.lane][r];
    }
}

struct Report {
    std::array<int, 3> checks{};
    std::string device = "null";
    std::vector<std::array<double, 3>> rounds;
};

// 8192² = 2²⁶。按位构造正的有限 FP32 数，全程无需把大整数舍入成浮点数。
// 三种方法各用一段互不重叠的标记。输出预先清零，遗漏写入也会被发现。
static_assert(sizeof(float) == 4 && std::numeric_limits<float>::is_iec559);
float marker(int method, int position) {
    const std::uint32_t bits = 0x3f800000u + (std::uint32_t(method) << 26) + position;
    float value;
    std::memcpy(&value, &bits, sizeof(value));
    return value;
}

void fill_input(std::vector<float>& data, int method) {
    for (int i = 0; i < static_cast<int>(data.size()); ++i)
        data[i] = marker(method, i);
}

// 顺序检查输出，用转置定义还原输入下标，不依赖线程坐标或分块方式。
int check(Shape s, int method, const std::vector<float>& output) {
    for (int r = 0; r < s.cols; ++r) {
        for (int c = 0; c < s.rows; ++c) {
            if (output[r * s.rows + c] != marker(method, c * s.cols + r)) {
                std::ostringstream msg;
                msg << names[method] << " mismatch at output[" << r << "][" << c << "]";
                throw std::runtime_error(msg.str());
            }
        }
    }
    return s.size();
}

#ifdef TURNLAB_HOST_ONLY

constexpr const char* backend = "host";
constexpr int warmup = 0;

// 同一块内先完成全部读，再开始写。这只模拟屏障两侧的数据依赖。
template<int pitch>
void host_block(int bx, int by, Shape s, const float* input, float* output) {
    float tile[side][pitch]{};
    for (int w = 0; w < block_rows; ++w)
        for (int lane = 0; lane < side; ++lane)
            read_tile({bx, by, lane, w}, s, input, tile);
    for (int w = 0; w < block_rows; ++w)
        for (int lane = 0; lane < side; ++lane)
            write_tile({bx, by, lane, w}, s, tile, output);
}

Report run(Shape s, int, int) {
    Report report;
    std::vector<float> input(s.size());
    for (int method = 0; method < 3; ++method) {
        fill_input(input, method);
        std::vector<float> output(s.size(), 0.0f);
        for (int by = 0; by < s.grid_y(); ++by) {
            for (int bx = 0; bx < s.grid_x(); ++bx) {
                if (method == 0) {
                    for (int w = 0; w < block_rows; ++w)
                        for (int lane = 0; lane < side; ++lane)
                            direct_lane({bx, by, lane, w}, s, input.data(), output.data());
                } else if (method == 1) {
                    host_block<32>(bx, by, s, input.data(), output.data());
                } else {
                    host_block<33>(bx, by, s, input.data(), output.data());
                }
            }
        }
        report.checks[method] = check(s, method, output);
    }
    return report;
}

#else

constexpr const char* backend = "cuda";
constexpr int warmup = 6;

LANE_FN Thread current_thread() {
    return {int(blockIdx.x), int(blockIdx.y), int(threadIdx.x), int(threadIdx.y)};
}

__global__ void direct(Shape s, const float* input, float* output) {
    direct_lane(current_thread(), s, input, output);
}

__global__ void tile32(Shape s, const float* input, float* output) {
    __shared__ float tile[32][32];
    const Thread t = current_thread();
    read_tile(t, s, input, tile);
    __syncthreads();  // 即使本线程没有读入有效元素，也必须参加同步。
    write_tile(t, s, tile, output);
}

__global__ void tile33(Shape s, const float* input, float* output) {
    __shared__ float tile[32][33];  // 第 33 列只改变行距，不存放矩阵元素。
    const Thread t = current_thread();
    read_tile(t, s, input, tile);
    __syncthreads();
    write_tile(t, s, tile, output);
}

void require_cuda(cudaError_t status, const char* operation) {
    if (status != cudaSuccess)
        throw std::runtime_error(std::string(operation) + ": " + cudaGetErrorString(status));
}
#define CUDA_OK(call) require_cuda((call), #call)

void launch(int method, Shape s, const float* input, float* output) {
    const dim3 grid(s.grid_x(), s.grid_y()), block(side, block_rows);
    if (method == 0) direct<<<grid, block>>>(s, input, output);
    else if (method == 1) tile32<<<grid, block>>>(s, input, output);
    else tile33<<<grid, block>>>(s, input, output);
    CUDA_OK(cudaGetLastError());
}

std::string device_info() {
    int id, driver, runtime;
    cudaDeviceProp prop{};
    CUDA_OK(cudaGetDevice(&id));
    CUDA_OK(cudaGetDeviceProperties(&prop, id));
    CUDA_OK(cudaDriverGetVersion(&driver));
    CUDA_OK(cudaRuntimeGetVersion(&runtime));
    std::ostringstream out;
    out << R"({"name":")";
    for (unsigned char ch : std::string(prop.name)) {
        if (ch == '"' || ch == '\\') out << '\\';
        if (ch < 32)
            out << "\\u00" << std::hex << std::setw(2) << std::setfill('0') << int(ch) << std::dec;
        else
            out << ch;
    }
    out << R"(","major":)" << prop.major << R"(,"minor":)" << prop.minor
        << R"(,"driver":)" << driver << R"(,"runtime":)" << runtime << '}';
    return out.str();
}

Report run(Shape s, int repeat, int inner) {
    Report report;
    report.device = device_info();
    const std::size_t bytes = s.size() * sizeof(float);
    std::vector<float> scratch(s.size());
    float* input[3]{};
    float* output[3]{};
    // 每种方法独占一对缓冲区。先逐项检验，全部通过后才进行计时。
    for (int m = 0; m < 3; ++m) {
        CUDA_OK(cudaMalloc(&input[m], bytes));
        CUDA_OK(cudaMalloc(&output[m], bytes));
        fill_input(scratch, m);
        CUDA_OK(cudaMemcpy(input[m], scratch.data(), bytes, cudaMemcpyHostToDevice));
        CUDA_OK(cudaMemset(output[m], 0, bytes));
        launch(m, s, input[m], output[m]);
        CUDA_OK(cudaMemcpy(scratch.data(), output[m], bytes, cudaMemcpyDeviceToHost));
        check(s, m, scratch);
    }

    cudaEvent_t start, stop;
    CUDA_OK(cudaEventCreate(&start));
    CUDA_OK(cudaEventCreate(&stop));
    for (int r = 0; r < warmup; ++r)
        for (int m : order[r % 6]) launch(m, s, input[m], output[m]);
    CUDA_OK(cudaDeviceSynchronize());
    for (auto buffer : output) CUDA_OK(cudaMemset(buffer, 0, bytes));
    CUDA_OK(cudaDeviceSynchronize());

    report.rounds.resize(repeat);
    for (int r = 0; r < repeat; ++r) {
        for (int i = 0; i < 3; ++i) {
            const int m = order[r % 6][i];
            CUDA_OK(cudaEventRecord(start));
            for (int j = 0; j < inner; ++j) launch(m, s, input[m], output[m]);
            CUDA_OK(cudaEventRecord(stop));
            CUDA_OK(cudaEventSynchronize(stop));
            float ms;
            CUDA_OK(cudaEventElapsedTime(&ms, start, stop));
            if (!std::isfinite(ms) || ms <= 0)
                throw std::runtime_error("Invalid event interval. Try a larger INNER.");
            report.rounds[r][i] = static_cast<double>(ms) / inner;
        }
    }

    // 使用计时阶段实际留下的输出。拷回和验证均在计时区间外。
    for (int m = 0; m < 3; ++m) {
        CUDA_OK(cudaMemcpy(scratch.data(), output[m], bytes, cudaMemcpyDeviceToHost));
        report.checks[m] = check(s, m, scratch);
        CUDA_OK(cudaFree(input[m]));
        CUDA_OK(cudaFree(output[m]));
    }
    CUDA_OK(cudaEventDestroy(start));
    CUDA_OK(cudaEventDestroy(stop));
    return report;
}

#endif

int integer(const char* text, int high) {
    int x = 0;
    const char* end = text + std::strlen(text);
    auto result = std::from_chars(text, end, x);
    if (result.ec != std::errc{} || result.ptr != end || x < 1 || x > high)
        throw std::invalid_argument(std::string("Invalid integer argument: ") + text);
    return x;
}

void print_json(const Report& report, Shape s) {
    std::cout << R"({"backend":")" << backend << R"(","rows":)" << s.rows
              << R"(,"cols":)" << s.cols << R"(,"checks":{)";
    for (int m = 0; m < 3; ++m)
        std::cout << (m ? ",\"" : "\"") << names[m] << "\":" << report.checks[m];
    std::cout << R"(},"device":)" << report.device << R"(,"warmup":)" << warmup
              << R"(,"rounds":[)" << std::setprecision(16);
    for (std::size_t r = 0; r < report.rounds.size(); ++r) {
        if (r) std::cout << ',';
        const auto& ms = report.rounds[r];
        const auto& p = order[r % 6];
        std::cout << R"({"order":[")" << names[p[0]] << "\",\"" << names[p[1]]
                  << "\",\"" << names[p[2]] << R"("],"ms":[)" << ms[0] << ','
                  << ms[1] << ',' << ms[2] << "]}";
    }
    std::cout << "]}\n";
}

int main(int argc, char** argv) {
    try {
        if (argc != 5) throw std::invalid_argument("Expected ROWS COLS REPEAT INNER");
        const Shape shape{integer(argv[1], 8192), integer(argv[2], 8192)};
        const int repeat = integer(argv[3], 300), inner = integer(argv[4], 100);
        if (repeat % 6 != 0) throw std::invalid_argument("REPEAT must be a multiple of 6");
        print_json(run(shape, repeat, inner), shape);
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
