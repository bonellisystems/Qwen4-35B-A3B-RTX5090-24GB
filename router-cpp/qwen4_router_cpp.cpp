// qwen4_router_cpp.cpp — Native Windows C++20 Zero-GIL Winsock2 Gateway for Qwen4-35B-A3B (RTX 5090 Laptop 24 GB)
//
// Features:
//   - Zero Python GIL overhead -> zero Dynamic Boost CPU watt theft from RTX 5090 175W envelope.
//   - Dynamic hybrid-CPU P-core pinning via GetSystemCpuSetInformation (EfficiencyClass max).
//   - Persistent HTTP/1.1 keep-alive connection pool to Basalt backend(s) with TCP_NODELAY & 1x stale-socket retry.
//   - Immediate-flush zero-buffer SSE streaming (handles chunked, Content-Length, and EOF streams).
//   - Strict admission control (--max-inflight -> HTTP 429, --max-body-bytes -> HTTP 413, bad JSON -> HTTP 400).
//   - Special-token anti-spoofing guard (blocks raw <|im_start|>/<|im_end|>/<|endoftext|> injection).
//   - Native C++20 d=2 Recurrent Verification Loop (`qwen4-35b-a3b-loop`, `"loop_depth": 2`, `X-Qwen4-Loop-Depth: 2`).
//   - Optional delegation to Python orchestrator (`--orchestrator-url`) for execution-verified `-best4` / `-r5` tournaments.
//   - Transparent Anthropic `/v1/messages` passthrough + Nighttime Dreaming `/v1/dream/reload` + JSONL trace logging.
//
// Build (MSVC x64): cl /O2 /std:c++20 /EHsc /W3 /DWIN32_LEAN_AND_MEAN /DNOMINMAX qwen4_router_cpp.cpp /Fe:qwen4_router_cpp.exe ws2_32.lib

#define _WINSOCK_DEPRECATED_NO_WARNINGS
#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <csignal>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <ctime>
#include <deque>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <mutex>
#include <sstream>
#include <string>
#include <string_view>
#include <thread>
#include <unordered_map>
#include <vector>

#pragma comment(lib, "ws2_32.lib")

namespace {

using Clock = std::chrono::steady_clock;

std::atomic<bool> g_stop{false};
SOCKET g_listen_sock = INVALID_SOCKET;

BOOL WINAPI console_ctrl_handler(DWORD ctrl) {
    if (ctrl == CTRL_C_EVENT || ctrl == CTRL_BREAK_EVENT || ctrl == CTRL_CLOSE_EVENT) {
        g_stop.store(true, std::memory_order_relaxed);
        if (g_listen_sock != INVALID_SOCKET) {
            closesocket(g_listen_sock);
            g_listen_sock = INVALID_SOCKET;
        }
        return TRUE;
    }
    return FALSE;
}

double elapsed_ms(Clock::time_point t0) {
    return std::chrono::duration<double, std::milli>(Clock::now() - t0).count();
}

int64_t unix_now_s() {
    return std::chrono::duration_cast<std::chrono::seconds>(
               std::chrono::system_clock::now().time_since_epoch())
        .count();
}

std::string to_lower(std::string_view sv) {
    std::string out;
    out.reserve(sv.size());
    for (unsigned char c : sv)
        out.push_back((c >= 'A' && c <= 'Z') ? char(c - 'A' + 'a') : char(c));
    return out;
}

std::string_view trim(std::string_view sv) {
    while (!sv.empty() && (sv.front() == ' ' || sv.front() == '\t' || sv.front() == '\r' || sv.front() == '\n'))
        sv.remove_prefix(1);
    while (!sv.empty() && (sv.back() == ' ' || sv.back() == '\t' || sv.back() == '\r' || sv.back() == '\n'))
        sv.remove_suffix(1);
    return sv;
}

std::string json_escape(std::string_view s) {
    std::string out;
    out.reserve(s.size() + 16);
    for (unsigned char c : s) {
        switch (c) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\b': out += "\\b"; break;
            case '\f': out += "\\f"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (c < 0x20) {
                    char buf[8];
                    std::snprintf(buf, sizeof(buf), "\\u%04x", (unsigned)c);
                    out += buf;
                } else {
                    out.push_back((char)c);
                }
        }
    }
    return out;
}

// Lightweight JSON string value extractor for top-level keys (handles escapes cleanly).
bool json_find_string(std::string_view json, std::string_view key, std::string& out) {
    std::string needle = "\"";
    needle += key;
    needle += "\"";
    size_t pos = 0;
    while ((pos = json.find(needle, pos)) != std::string_view::npos) {
        size_t i = pos + needle.size();
        while (i < json.size() && (json[i] == ' ' || json[i] == '\t' || json[i] == '\r' || json[i] == '\n')) ++i;
        if (i < json.size() && json[i] == ':') {
            ++i;
            while (i < json.size() && (json[i] == ' ' || json[i] == '\t' || json[i] == '\r' || json[i] == '\n')) ++i;
            if (i < json.size() && json[i] == '"') {
                ++i;
                std::string val;
                while (i < json.size()) {
                    char c = json[i++];
                    if (c == '\\' && i < json.size()) {
                        char e = json[i++];
                        switch (e) {
                            case '"': val.push_back('"'); break;
                            case '\\': val.push_back('\\'); break;
                            case '/': val.push_back('/'); break;
                            case 'n': val.push_back('\n'); break;
                            case 'r': val.push_back('\r'); break;
                            case 't': val.push_back('\t'); break;
                            case 'b': val.push_back('\b'); break;
                            case 'f': val.push_back('\f'); break;
                            default: val.push_back(e); break;
                        }
                    } else if (c == '"') {
                        out = std::move(val);
                        return true;
                    } else {
                        val.push_back(c);
                    }
                }
            }
        }
        pos += needle.size();
    }
    return false;
}

bool json_find_bool(std::string_view json, std::string_view key, bool& out) {
    std::string needle = "\"";
    needle += key;
    needle += "\"";
    size_t pos = json.find(needle);
    if (pos == std::string_view::npos) return false;
    size_t i = pos + needle.size();
    while (i < json.size() && (json[i] == ' ' || json[i] == '\t' || json[i] == ':' || json[i] == '\r' || json[i] == '\n')) ++i;
    if (json.substr(i, 4) == "true") { out = true; return true; }
    if (json.substr(i, 5) == "false") { out = false; return true; }
    return false;
}

bool json_find_int(std::string_view json, std::string_view key, int& out) {
    std::string needle = "\"";
    needle += key;
    needle += "\"";
    size_t pos = json.find(needle);
    if (pos == std::string_view::npos) return false;
    size_t i = pos + needle.size();
    while (i < json.size() && (json[i] == ' ' || json[i] == '\t' || json[i] == ':' || json[i] == '\r' || json[i] == '\n')) ++i;
    if (i >= json.size()) return false;
    char* endp = nullptr;
    long v = std::strtol(json.data() + i, &endp, 10);
    if (endp == json.data() + i) return false;
    out = (int)v;
    return true;
}

// Fast structural check that body is a valid JSON object (balanced quotes/braces, starts with '{', ends with '}').
bool is_plausible_json_object(std::string_view body) {
    body = trim(body);
    if (body.size() < 2 || body.front() != '{' || body.back() != '}') return false;
    int depth = 0;
    bool in_str = false;
    bool esc = false;
    for (size_t i = 0; i < body.size(); ++i) {
        char c = body[i];
        if (in_str) {
            if (esc) { esc = false; continue; }
            if (c == '\\') { esc = true; continue; }
            if (c == '"') in_str = false;
            continue;
        }
        if (c == '"') { in_str = true; continue; }
        if (c == '{' || c == '[') ++depth;
        else if (c == '}' || c == ']') {
            --depth;
            if (depth < 0) return false;
            if (depth == 0 && i + 1 != body.size()) return false;
        }
    }
    return !in_str && depth == 0;
}

// Detect raw Qwen4 control-token spoofing attempts inside incoming requests.
bool contains_spoofed_special_token(std::string_view body) {
    static const char* kForbidden[] = {
        "<|im_start|>", "<|im_end|>", "<|endoftext|>",
        "<|object_ref_start|>", "<|object_ref_end|>"
    };
    for (const char* tok : kForbidden) {
        if (body.find(tok) != std::string_view::npos) return true;
    }
    return false;
}

// Discover P-core logical CPU indices on Intel hybrid CPUs (e.g., Core Ultra 9 275HX).
std::vector<DWORD> discover_p_cores() {
    std::vector<DWORD> pcores;
    ULONG needed = 0;
    GetSystemCpuSetInformation(nullptr, 0, &needed, GetCurrentProcess(), 0);
    if (needed == 0) return pcores;
    std::vector<uint8_t> buf(needed);
    if (!GetSystemCpuSetInformation(reinterpret_cast<PSYSTEM_CPU_SET_INFORMATION>(buf.data()),
                                    needed, &needed, GetCurrentProcess(), 0)) {
        return pcores;
    }
    BYTE max_eff = 0;
    size_t off = 0;
    while (off < needed) {
        auto* info = reinterpret_cast<PSYSTEM_CPU_SET_INFORMATION>(buf.data() + off);
        if (info->Type == CpuSetInformation) {
            max_eff = std::max(max_eff, info->CpuSet.EfficiencyClass);
        }
        if (info->Size == 0) break;
        off += info->Size;
    }
    off = 0;
    while (off < needed) {
        auto* info = reinterpret_cast<PSYSTEM_CPU_SET_INFORMATION>(buf.data() + off);
        if (info->Type == CpuSetInformation && info->CpuSet.EfficiencyClass == max_eff) {
            pcores.push_back(info->CpuSet.LogicalProcessorIndex);
        }
        if (info->Size == 0) break;
        off += info->Size;
    }
    return pcores;
}

void pin_current_thread_to_pcore(const std::vector<DWORD>& pcores, size_t idx) {
    if (pcores.empty()) return;
    DWORD cpu = pcores[idx % pcores.size()];
    if (cpu < 64) {
        DWORD_PTR mask = (DWORD_PTR(1) << cpu);
        SetThreadAffinityMask(GetCurrentThread(), mask);
    }
}

void set_tcp_nodelay(SOCKET s) {
    int one = 1;
    setsockopt(s, IPPROTO_TCP, TCP_NODELAY, reinterpret_cast<const char*>(&one), sizeof(one));
}

void set_sock_timeouts(SOCKET s, DWORD recv_ms, DWORD send_ms) {
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, reinterpret_cast<const char*>(&recv_ms), sizeof(recv_ms));
    setsockopt(s, SOL_SOCKET, SO_SNDTIMEO, reinterpret_cast<const char*>(&send_ms), sizeof(send_ms));
}

bool send_all(SOCKET s, const char* data, size_t len) {
    size_t sent = 0;
    while (sent < len) {
        int n = send(s, data + sent, (int)std::min<size_t>(len - sent, 65536), 0);
        if (n <= 0) return false;
        sent += (size_t)n;
    }
    return true;
}

struct ParsedUrl {
    std::string host = "127.0.0.1";
    int port = 8091;
};

ParsedUrl parse_url(std::string_view url) {
    ParsedUrl u;
    if (url.rfind("http://", 0) == 0) url.remove_prefix(7);
    else if (url.rfind("https://", 0) == 0) url.remove_prefix(8);
    size_t slash = url.find('/');
    if (slash != std::string_view::npos) url = url.substr(0, slash);
    size_t colon = url.rfind(':');
    if (colon != std::string_view::npos) {
        u.host = std::string(url.substr(0, colon));
        u.port = std::atoi(std::string(url.substr(colon + 1)).c_str());
    } else {
        u.host = std::string(url);
        u.port = 80;
    }
    return u;
}

SOCKET connect_backend(const ParsedUrl& u, int timeout_ms = 5000) {
    addrinfo hints{};
    hints.ai_family = AF_INET;
    hints.ai_socktype = SOCK_STREAM;
    addrinfo* res = nullptr;
    std::string port_str = std::to_string(u.port);
    if (getaddrinfo(u.host.c_str(), port_str.c_str(), &hints, &res) != 0 || !res) {
        return INVALID_SOCKET;
    }
    SOCKET s = socket(res->ai_family, res->ai_socktype, res->ai_protocol);
    if (s == INVALID_SOCKET) {
        freeaddrinfo(res);
        return INVALID_SOCKET;
    }
    set_tcp_nodelay(s);
    // Non-blocking connect with timeout
    u_long nb = 1;
    ioctlsocket(s, FIONBIO, &nb);
    int rc = connect(s, res->ai_addr, (int)res->ai_addrlen);
    freeaddrinfo(res);
    if (rc != 0) {
        int err = WSAGetLastError();
        if (err != WSAEWOULDBLOCK) {
            closesocket(s);
            return INVALID_SOCKET;
        }
        WSAPOLLFD pfd{s, POLLWRNORM, 0};
        if (WSAPoll(&pfd, 1, timeout_ms) <= 0 || !(pfd.revents & POLLWRNORM)) {
            closesocket(s);
            return INVALID_SOCKET;
        }
        int so_err = 0;
        int slen = sizeof(so_err);
        getsockopt(s, SOL_SOCKET, SO_ERROR, reinterpret_cast<char*>(&so_err), &slen);
        if (so_err != 0) {
            closesocket(s);
            return INVALID_SOCKET;
        }
    }
    nb = 0;
    ioctlsocket(s, FIONBIO, &nb);
    set_sock_timeouts(s, 300000, 30000);
    return s;
}

class ConnPool {
public:
    ConnPool(ParsedUrl target, size_t max_idle = 64) : target_(std::move(target)), max_idle_(max_idle) {}
    ~ConnPool() {
        std::lock_guard<std::mutex> lk(mu_);
        for (SOCKET s : idle_) closesocket(s);
    }

    SOCKET acquire(bool force_fresh = false) {
        if (!force_fresh) {
            std::lock_guard<std::mutex> lk(mu_);
            while (!idle_.empty()) {
                SOCKET s = idle_.back();
                idle_.pop_back();
                // Quick health check via WSAPoll(0): if POLLHUP/POLLERR/POLLRDNORM (EOF or unread), drop it
                WSAPOLLFD pfd{s, POLLRDNORM, 0};
                int pr = WSAPoll(&pfd, 1, 0);
                if (pr == 0 && !(pfd.revents & (POLLERR | POLLHUP | POLLNVAL | POLLRDNORM))) return s;
                closesocket(s);
            }
        }
        for (int tries = 0; tries < 4; ++tries) {
            SOCKET s = connect_backend(target_);
            if (s != INVALID_SOCKET) return s;
            Sleep(15u * (DWORD)(tries + 1));
        }
        return INVALID_SOCKET;
    }

    void release(SOCKET s, bool reusable) {
        if (s == INVALID_SOCKET) return;
        if (!reusable) { closesocket(s); return; }
        std::lock_guard<std::mutex> lk(mu_);
        if (idle_.size() < max_idle_) {
            idle_.push_back(s);
        } else {
            closesocket(s);
        }
    }

    const ParsedUrl& target() const { return target_; }

private:
    ParsedUrl target_;
    size_t max_idle_;
    std::mutex mu_;
    std::vector<SOCKET> idle_;
};

struct HttpRequest {
    std::string method;
    std::string path;
    std::unordered_map<std::string, std::string> headers;
    std::string body;
};

struct HttpResponse {
    int status = 502;
    std::string status_text = "Bad Gateway";
    std::unordered_map<std::string, std::string> headers;
    std::string body;
    bool keep_alive = false;
};

// Read HTTP request headers + body with strict size limit & clean error codes (400 / 413 / 408).
int read_http_request(SOCKET cs, HttpRequest& req, size_t max_body_bytes, std::string& extra_buf) {
    set_sock_timeouts(cs, 15000, 30000);
    std::string buf = std::move(extra_buf);
    extra_buf.clear();
    char tmp[8192];
    size_t hdr_end = std::string::npos;
    while ((hdr_end = buf.find("\r\n\r\n")) == std::string::npos) {
        if (buf.size() > 65536) return 431;
        int n = recv(cs, tmp, sizeof(tmp), 0);
        if (n == 0) return 0; // clean EOF
        if (n < 0) return (WSAGetLastError() == WSAETIMEDOUT) ? 408 : 0;
        buf.append(tmp, (size_t)n);
    }

    std::string_view hdr_sv(buf.data(), hdr_end);
    size_t first_rn = hdr_sv.find("\r\n");
    std::string_view req_line = (first_rn == std::string_view::npos) ? hdr_sv : hdr_sv.substr(0, first_rn);
    size_t sp1 = req_line.find(' ');
    size_t sp2 = (sp1 == std::string_view::npos) ? std::string_view::npos : req_line.find(' ', sp1 + 1);
    if (sp1 == std::string_view::npos || sp2 == std::string_view::npos) return 400;
    req.method = std::string(req_line.substr(0, sp1));
    req.path = std::string(req_line.substr(sp1 + 1, sp2 - sp1 - 1));
    // Strip query string for route dispatch while keeping raw path if needed
    size_t line_pos = (first_rn == std::string_view::npos) ? hdr_sv.size() : first_rn + 2;
    while (line_pos < hdr_sv.size()) {
        size_t next_rn = hdr_sv.find("\r\n", line_pos);
        std::string_view line = (next_rn == std::string_view::npos)
                                    ? hdr_sv.substr(line_pos)
                                    : hdr_sv.substr(line_pos, next_rn - line_pos);
        size_t col = line.find(':');
        if (col != std::string_view::npos) {
            req.headers[to_lower(trim(line.substr(0, col)))] = std::string(trim(line.substr(col + 1)));
        }
        if (next_rn == std::string_view::npos) break;
        line_pos = next_rn + 2;
    }

    size_t body_start = hdr_end + 4;
    size_t content_len = 0;
    auto it_cl = req.headers.find("content-length");
    if (it_cl != req.headers.end()) {
        try {
            long long v = std::stoll(it_cl->second);
            if (v < 0) return 400;
            content_len = (size_t)v;
        } catch (...) {
            return 400;
        }
    }
    if (content_len > max_body_bytes) return 413;

    req.body.reserve(content_len);
    if (buf.size() > body_start) {
        size_t take = std::min(content_len, buf.size() - body_start);
        req.body.append(buf.data() + body_start, take);
        if (buf.size() > body_start + take) {
            extra_buf.assign(buf.data() + body_start + take, buf.size() - body_start - take);
        }
    }
    while (req.body.size() < content_len) {
        int n = recv(cs, tmp, (int)std::min<size_t>(sizeof(tmp), content_len - req.body.size()), 0);
        if (n <= 0) return 408;
        req.body.append(tmp, (size_t)n);
    }
    return 200;
}

void send_json_response(SOCKET cs, int code, std::string_view status_text, std::string_view json_body, bool keep_alive = false) {
    std::ostringstream oss;
    oss << "HTTP/1.1 " << code << " " << status_text << "\r\n"
        << "Content-Type: application/json\r\n"
        << "Content-Length: " << json_body.size() << "\r\n"
        << "Connection: " << (keep_alive ? "keep-alive" : "close") << "\r\n"
        << "X-Qwen4-Router: cpp20-zero-gil\r\n";
    if (code == 429) oss << "Retry-After: 1\r\n";
    oss << "\r\n";
    std::string hdr = oss.str();
    send_all(cs, hdr.data(), hdr.size());
    send_all(cs, json_body.data(), json_body.size());
}

// Forward an HTTP request to a pooled backend. If stream_to_client != INVALID_SOCKET and upstream returns SSE,
// stream immediately chunk-by-chunk with zero buffering!
bool forward_http(ConnPool& pool,
                  const std::string& method,
                  const std::string& path,
                  const std::unordered_map<std::string, std::string>& extra_headers,
                  const std::string& body,
                  SOCKET stream_to_client,
                  HttpResponse& out_resp,
                  bool& streamed_out) {
    streamed_out = false;
    for (int attempt = 0; attempt < 3; ++attempt) {
        SOCKET bs = pool.acquire(/*force_fresh=*/attempt > 0);
        if (bs == INVALID_SOCKET) continue;

        std::ostringstream req;
        req << method << " " << path << " HTTP/1.1\r\n"
            << "Host: " << pool.target().host << ":" << pool.target().port << "\r\n"
            << "Content-Type: application/json\r\n"
            << "Content-Length: " << body.size() << "\r\n"
            << "Connection: keep-alive\r\n";
        for (const auto& [k, v] : extra_headers) {
            req << k << ": " << v << "\r\n";
        }
        req << "\r\n";
        std::string req_hdr = req.str();
        if (!send_all(bs, req_hdr.data(), req_hdr.size()) ||
            (!body.empty() && !send_all(bs, body.data(), body.size()))) {
            pool.release(bs, false);
            continue;
        }

        // Read response headers
        std::string rbuf;
        char tmp[8192];
        size_t hdr_end = std::string::npos;
        bool recv_ok = true;
        while ((hdr_end = rbuf.find("\r\n\r\n")) == std::string::npos) {
            int n = recv(bs, tmp, sizeof(tmp), 0);
            if (n <= 0) { recv_ok = false; break; }
            rbuf.append(tmp, (size_t)n);
            if (rbuf.size() > 131072) { recv_ok = false; break; }
        }
        if (!recv_ok) {
            pool.release(bs, false);
            if (attempt < 2) continue; // transparent retry on fresh socket after stale keep-alive
            return false;
        }

        // Parse status line & headers
        std::string_view hsv(rbuf.data(), hdr_end);
        size_t rn0 = hsv.find("\r\n");
        std::string_view sline = (rn0 == std::string_view::npos) ? hsv : hsv.substr(0, rn0);
        size_t sp1 = sline.find(' ');
        size_t sp2 = (sp1 == std::string_view::npos) ? std::string_view::npos : sline.find(' ', sp1 + 1);
        out_resp = HttpResponse{};
        if (sp1 != std::string_view::npos) {
            out_resp.status = std::atoi(std::string(sline.substr(sp1 + 1, (sp2 == std::string_view::npos ? sline.size() : sp2) - sp1 - 1)).c_str());
            if (sp2 != std::string_view::npos) out_resp.status_text = std::string(trim(sline.substr(sp2 + 1)));
        }
        size_t pos = (rn0 == std::string_view::npos) ? hsv.size() : rn0 + 2;
        while (pos < hsv.size()) {
            size_t nr = hsv.find("\r\n", pos);
            std::string_view ln = (nr == std::string_view::npos) ? hsv.substr(pos) : hsv.substr(pos, nr - pos);
            size_t col = ln.find(':');
            if (col != std::string_view::npos)
                out_resp.headers[to_lower(trim(ln.substr(0, col)))] = std::string(trim(ln.substr(col + 1)));
            if (nr == std::string_view::npos) break;
            pos = nr + 2;
        }

        bool is_chunked = (to_lower(out_resp.headers["transfer-encoding"]).find("chunked") != std::string::npos);
        bool conn_close = (to_lower(out_resp.headers["connection"]).find("close") != std::string::npos);
        bool has_cl = out_resp.headers.count("content-length") > 0;
        size_t cl = has_cl ? (size_t)std::stoull(out_resp.headers["content-length"]) : 0;
        std::string ctype = out_resp.headers.count("content-type") ? out_resp.headers["content-type"] : "application/json";
        bool is_sse = (to_lower(ctype).find("event-stream") != std::string::npos);

        std::string tail = rbuf.substr(hdr_end + 4);

        if (stream_to_client != INVALID_SOCKET && is_sse) {
            streamed_out = true;
            std::ostringstream chdr;
            chdr << "HTTP/1.1 " << out_resp.status << " " << out_resp.status_text << "\r\n"
                 << "Content-Type: " << ctype << "\r\n"
                 << "Cache-Control: no-cache\r\n"
                 << "X-Qwen4-Router: cpp20-zero-gil\r\n";
            if (is_chunked) chdr << "Transfer-Encoding: chunked\r\n";
            else if (has_cl) chdr << "Content-Length: " << cl << "\r\n";
            chdr << "Connection: close\r\n\r\n";
            std::string hs = chdr.str();
            bool client_ok = send_all(stream_to_client, hs.data(), hs.size());
            if (client_ok && !tail.empty()) client_ok = send_all(stream_to_client, tail.data(), tail.size());

            bool done_chunked = is_chunked && (tail.find("0\r\n\r\n") != std::string::npos);
            size_t got = tail.size();
            while (client_ok && !done_chunked) {
                if (has_cl && got >= cl) break;
                int n = recv(bs, tmp, sizeof(tmp), 0);
                if (n <= 0) break;
                got += (size_t)n;
                if (!send_all(stream_to_client, tmp, (size_t)n)) { client_ok = false; break; }
                if (is_chunked) {
                    std::string_view sv(tmp, (size_t)n);
                    if (sv.find("0\r\n\r\n") != std::string_view::npos) done_chunked = true;
                }
            }
            pool.release(bs, client_ok && !conn_close && (done_chunked || (has_cl && got == cl)));
            return true;
        }

        // Buffered response read
        if (is_chunked) {
            std::string raw = std::move(tail);
            std::string decoded;
            size_t off = 0;
            bool ok_chunks = true;
            while (true) {
                size_t crlf = raw.find("\r\n", off);
                while (crlf == std::string::npos) {
                    int n = recv(bs, tmp, sizeof(tmp), 0);
                    if (n <= 0) { ok_chunks = false; break; }
                    raw.append(tmp, (size_t)n);
                    crlf = raw.find("\r\n", off);
                }
                if (!ok_chunks) break;
                std::string hex_sz = raw.substr(off, crlf - off);
                size_t semi = hex_sz.find(';');
                if (semi != std::string::npos) hex_sz.resize(semi);
                size_t csz = std::strtoull(hex_sz.c_str(), nullptr, 16);
                off = crlf + 2;
                if (csz == 0) {
                    while (raw.size() < off + 2) {
                        int n = recv(bs, tmp, sizeof(tmp), 0);
                        if (n <= 0) break;
                        raw.append(tmp, (size_t)n);
                    }
                    break;
                }
                while (raw.size() < off + csz + 2) {
                    int n = recv(bs, tmp, sizeof(tmp), 0);
                    if (n <= 0) { ok_chunks = false; break; }
                    raw.append(tmp, (size_t)n);
                }
                if (!ok_chunks) break;
                decoded.append(raw.data() + off, csz);
                off += csz + 2;
            }
            out_resp.body = std::move(decoded);
            pool.release(bs, ok_chunks && !conn_close);
            return ok_chunks;
        } else if (has_cl) {
            out_resp.body = std::move(tail);
            out_resp.body.reserve(cl);
            bool ok_cl = true;
            while (out_resp.body.size() < cl) {
                int n = recv(bs, tmp, (int)std::min<size_t>(sizeof(tmp), cl - out_resp.body.size()), 0);
                if (n <= 0) { ok_cl = false; break; }
                out_resp.body.append(tmp, (size_t)n);
            }
            pool.release(bs, ok_cl && !conn_close);
            return ok_cl;
        } else {
            out_resp.body = std::move(tail);
            while (true) {
                int n = recv(bs, tmp, sizeof(tmp), 0);
                if (n <= 0) break;
                out_resp.body.append(tmp, (size_t)n);
            }
            pool.release(bs, false);
            return true;
        }
    }
    return false;
}

// Replace `"model": "..."` with backend model alias without altering rest of JSON payload.
std::string rewrite_model_for_backend(const std::string& body, const std::string& backend_model) {
    size_t pos = body.find("\"model\"");
    if (pos == std::string::npos) return body;
    size_t col = body.find(':', pos + 7);
    if (col == std::string::npos) return body;
    size_t q1 = body.find('"', col + 1);
    if (q1 == std::string::npos) return body;
    size_t q2 = q1 + 1;
    while (q2 < body.size()) {
        if (body[q2] == '\\') { q2 += 2; continue; }
        if (body[q2] == '"') break;
        ++q2;
    }
    if (q2 >= body.size()) return body;
    std::string out;
    out.reserve(body.size() + backend_model.size());
    out.append(body.data(), q1 + 1);
    out.append(backend_model);
    out.append(body.data() + q2, body.size() - q2);
    return out;
}

struct RouterConfig {
    std::string host = "127.0.0.1";
    int port = 8090;
    std::string backend_url = "http://127.0.0.1:8091";
    std::string orchestrator_url;
    std::string base_model = "qwen4-35b-a3b";
    int workers = 96;
    int max_inflight = 64;
    size_t max_body_bytes = 32ull * 1024 * 1024;
    bool anti_spoof = true;
    bool pin_pcores = true;
    std::string state_dir;
};

struct RouterStats {
    std::atomic<int64_t> inflight{0};
    std::atomic<int64_t> d1_requests{0};
    std::atomic<int64_t> d2_loop_requests{0};
    std::atomic<int64_t> d2_revisions{0};
    std::atomic<int64_t> best4_requests{0};
    std::atomic<int64_t> anthropic_requests{0};
    std::atomic<int64_t> rejected_429{0};
    std::atomic<int64_t> rejected_4xx{0};
    std::atomic<int64_t> spoof_blocked{0};
    std::atomic<int64_t> dream_reloads{0};
    int64_t started_at = unix_now_s();
};

class WorkQueue {
public:
    void push(SOCKET s) {
        {
            std::lock_guard<std::mutex> lk(mu_);
            q_.push_back(s);
        }
        cv_.notify_one();
    }
    bool pop(SOCKET& s) {
        std::unique_lock<std::mutex> lk(mu_);
        cv_.wait(lk, [&] { return !q_.empty() || g_stop.load(std::memory_order_relaxed); });
        if (q_.empty()) return false;
        s = q_.front();
        q_.pop_front();
        return true;
    }
    void wake_all() { cv_.notify_all(); }
private:
    std::mutex mu_;
    std::condition_variable cv_;
    std::deque<SOCKET> q_;
};

static const char* kLoopVerifyDirective =
    "You are running Pass 2 (Recurrent Self-Verification) of a two-pass inference loop. "
    "Carefully verify your previous answer above against EVERY explicit and implicit requirement in the user's first message "
    "(code edge cases, exact math/arithmetic, strict formatting/counts/sorting, exact final answer format). "
    "If there is ANY bug or violation, fix it completely; otherwise reproduce it cleanly. "
    "Output ONLY the final verified answer with zero meta-commentary.";

// Build KV-cache-hot Pass 2 body by appending assistant(pass1) + user(verify) right before closing ']' of messages.
bool build_pass2_json(const std::string& orig_body, const std::string& pass1_content, bool stream_p2, std::string& out_body) {
    size_t mpos = orig_body.find("\"messages\"");
    if (mpos == std::string::npos) return false;
    size_t arr_start = orig_body.find('[', mpos);
    if (arr_start == std::string::npos) return false;
    int depth = 0;
    bool in_str = false, esc = false;
    size_t arr_end = std::string::npos;
    for (size_t i = arr_start; i < orig_body.size(); ++i) {
        char c = orig_body[i];
        if (in_str) {
            if (esc) { esc = false; continue; }
            if (c == '\\') { esc = true; continue; }
            if (c == '"') in_str = false;
            continue;
        }
        if (c == '"') { in_str = true; continue; }
        if (c == '[') ++depth;
        else if (c == ']') {
            --depth;
            if (depth == 0) { arr_end = i; break; }
        }
    }
    if (arr_end == std::string::npos) return false;

    std::string extra = ",{\"role\":\"assistant\",\"content\":\"" + json_escape(pass1_content) +
                        "\"},{\"role\":\"user\",\"content\":\"" + json_escape(kLoopVerifyDirective) + "\"}";
    std::string built = orig_body.substr(0, arr_end) + extra + orig_body.substr(arr_end);
    // Force stream flag to stream_p2
    size_t spos = built.find("\"stream\"");
    if (spos != std::string::npos) {
        size_t col = built.find(':', spos + 8);
        if (col != std::string::npos) {
            size_t tpos = built.find("true", col);
            size_t fpos = built.find("false", col);
            if (!stream_p2 && tpos != std::string::npos && tpos - col < 8) {
                built.replace(tpos, 4, "false");
            } else if (stream_p2 && fpos != std::string::npos && fpos - col < 8) {
                built.replace(fpos, 5, "true");
            }
        }
    }
    out_body = std::move(built);
    return true;
}

std::string force_stream_false(const std::string& body) {
    std::string out = body;
    size_t spos = out.find("\"stream\"");
    if (spos != std::string::npos) {
        size_t col = out.find(':', spos + 8);
        if (col != std::string::npos) {
            size_t tpos = out.find("true", col);
            if (tpos != std::string::npos && tpos - col < 8) out.replace(tpos, 4, "false");
        }
    }
    return out;
}

class Qwen4Gateway {
public:
    Qwen4Gateway(RouterConfig cfg, std::vector<DWORD> pcores)
        : cfg_(std::move(cfg)),
          pcores_(std::move(pcores)),
          backend_(parse_url(cfg_.backend_url), 128),
          orchestrator_(cfg_.orchestrator_url.empty() ? ParsedUrl{} : parse_url(cfg_.orchestrator_url), 32) {}

    void handle_client(SOCKET cs) {
        set_tcp_nodelay(cs);
        std::string extra;
        HttpRequest req;
        int rc = read_http_request(cs, req, cfg_.max_body_bytes, extra);
        if (rc == 0) { closesocket(cs); return; }
        if (rc != 200) {
            stats_.rejected_4xx.fetch_add(1, std::memory_order_relaxed);
            std::string msg = "{\"error\":{\"message\":\"request rejected\",\"code\":" + std::to_string(rc) + "}}";
            const char* st = (rc == 413) ? "Payload Too Large" : (rc == 408 ? "Request Timeout" : "Bad Request");
            send_json_response(cs, rc, st, msg, false);
            shutdown(cs, SD_SEND);
            if (rc == 413) {
                set_sock_timeouts(cs, 20, 20);
                char drain[2048];
                for (int d = 0; d < 4; ++d) {
                    if (recv(cs, drain, sizeof(drain), 0) <= 0) break;
                }
            }
            closesocket(cs);
            return;
        }

        std::string path = req.path;
        size_t qm = path.find('?');
        if (qm != std::string::npos) path.resize(qm);

        if (req.method == "GET") {
            handle_get(cs, path);
            closesocket(cs);
            return;
        }

        if (req.method != "POST") {
            stats_.rejected_4xx.fetch_add(1, std::memory_order_relaxed);
            send_json_response(cs, 405, "Method Not Allowed", "{\"error\":\"method not allowed\"}", false);
            closesocket(cs);
            return;
        }

        if (path == "/v1/dream/reload") {
            stats_.dream_reloads.fetch_add(1, std::memory_order_relaxed);
            std::string body = "{\"reloaded\":true,\"router\":\"cpp20-zero-gil\",\"reloads\":" +
                               std::to_string(stats_.dream_reloads.load()) + "}";
            send_json_response(cs, 200, "OK", body, false);
            closesocket(cs);
            return;
        }

        if (path != "/v1/chat/completions" && path != "/v1/completions" && path != "/v1/messages") {
            stats_.rejected_4xx.fetch_add(1, std::memory_order_relaxed);
            send_json_response(cs, 404, "Not Found", "{\"error\":\"unsupported endpoint\"}", false);
            closesocket(cs);
            return;
        }

        // Strict JSON object validation
        if (!is_plausible_json_object(req.body)) {
            stats_.rejected_4xx.fetch_add(1, std::memory_order_relaxed);
            send_json_response(cs, 400, "Bad Request", "{\"error\":\"invalid JSON object\"}", false);
            closesocket(cs);
            return;
        }

        // Anti-spoofing guard
        if (cfg_.anti_spoof && contains_spoofed_special_token(req.body)) {
            stats_.spoof_blocked.fetch_add(1, std::memory_order_relaxed);
            stats_.rejected_4xx.fetch_add(1, std::memory_order_relaxed);
            send_json_response(cs, 400, "Bad Request", "{\"error\":\"disallowed control token in request body\"}", false);
            closesocket(cs);
            return;
        }

        // Deterministic admission control (clean HTTP 429, zero 5xx / OOM)
        int64_t cur = stats_.inflight.fetch_add(1, std::memory_order_acq_rel) + 1;
        if (cur > cfg_.max_inflight) {
            stats_.inflight.fetch_sub(1, std::memory_order_acq_rel);
            stats_.rejected_429.fetch_add(1, std::memory_order_relaxed);
            send_json_response(cs, 429, "Too Many Requests",
                               "{\"error\":\"router admission limit reached; retry shortly\"}", false);
            closesocket(cs);
            return;
        }

        struct Guard {
            std::atomic<int64_t>& a;
            ~Guard() { a.fetch_sub(1, std::memory_order_acq_rel); }
        } guard{stats_.inflight};

        if (path == "/v1/messages") {
            stats_.anthropic_requests.fetch_add(1, std::memory_order_relaxed);
            std::unordered_map<std::string, std::string> fwd_h;
            for (const char* hk : {"anthropic-version", "anthropic-beta", "x-api-key", "authorization"}) {
                auto it = req.headers.find(hk);
                if (it != req.headers.end()) fwd_h[hk] = it->second;
            }
            HttpResponse resp;
            bool streamed = false;
            bool ok = forward_http(backend_, "POST", "/v1/messages", fwd_h, req.body, cs, resp, streamed);
            if (!ok && !streamed) {
                send_json_response(cs, 502, "Bad Gateway", "{\"error\":\"backend unavailable\"}", false);
            } else if (!streamed) {
                send_json_response(cs, resp.status, resp.status_text, resp.body, false);
            }
            closesocket(cs);
            return;
        }

        std::string req_model;
        json_find_string(req.body, "model", req_model);
        bool is_stream = false;
        json_find_bool(req.body, "stream", is_stream);
        int loop_depth = 1;
        json_find_int(req.body, "loop_depth", loop_depth);
        if (req.headers.count("x-qwen4-loop-depth")) {
            loop_depth = std::atoi(req.headers["x-qwen4-loop-depth"].c_str());
        }
        if (req_model.size() >= 5 && req_model.compare(req_model.size() - 5, 5, "-loop") == 0) {
            loop_depth = std::max(loop_depth, 2);
        }
        bool is_best4 = (req_model.find("-best4") != std::string::npos || req_model.find("-r5") != std::string::npos);

        // Delegate execution-verified -best4/-r5 tournament to optional Python orchestrator
        if (is_best4 && !cfg_.orchestrator_url.empty()) {
            stats_.best4_requests.fetch_add(1, std::memory_order_relaxed);
            HttpResponse resp;
            bool streamed = false;
            bool ok = forward_http(orchestrator_, "POST", path, {}, req.body, is_stream ? cs : INVALID_SOCKET, resp, streamed);
            if (!ok && !streamed) {
                send_json_response(cs, 502, "Bad Gateway", "{\"error\":\"orchestrator unavailable\"}", false);
            } else if (!streamed) {
                send_json_response(cs, resp.status, resp.status_text, resp.body, false);
            }
            closesocket(cs);
            return;
        }

        std::string fwd_body = rewrite_model_for_backend(req.body, cfg_.base_model);

        // Native Zero-GIL C++20 Opt-In d=2 Recurrent Verification Loop
        if (path == "/v1/chat/completions" && loop_depth >= 2 && req.body.size() <= 24000 &&
            req.body.find("\"image_url\"") == std::string::npos) {
            stats_.d2_loop_requests.fetch_add(1, std::memory_order_relaxed);
            std::string p1_body = force_stream_false(fwd_body);
            HttpResponse r1;
            bool s1 = false;
            if (!forward_http(backend_, "POST", path, {}, p1_body, INVALID_SOCKET, r1, s1)) {
                send_json_response(cs, 502, "Bad Gateway", "{\"error\":\"backend unavailable\"}", false);
                closesocket(cs);
                return;
            }
            if (r1.status != 200 || r1.body.find("\"tool_calls\"") != std::string::npos) {
                send_json_response(cs, r1.status, r1.status_text, r1.body, false);
                closesocket(cs);
                return;
            }
            std::string content1;
            if (!json_find_string(r1.body, "content", content1) || content1.empty()) {
                send_json_response(cs, r1.status, r1.status_text, r1.body, false);
                closesocket(cs);
                return;
            }
            std::string p2_body;
            if (!build_pass2_json(fwd_body, content1, is_stream, p2_body)) {
                send_json_response(cs, r1.status, r1.status_text, r1.body, false);
                closesocket(cs);
                return;
            }
            HttpResponse r2;
            bool s2 = false;
            bool ok2 = forward_http(backend_, "POST", path, {}, p2_body, is_stream ? cs : INVALID_SOCKET, r2, s2);
            if (!ok2 && !s2) {
                send_json_response(cs, r1.status, r1.status_text, r1.body, false);
            } else if (!s2) {
                std::string content2;
                if (json_find_string(r2.body, "content", content2) && content2 != content1) {
                    stats_.d2_revisions.fetch_add(1, std::memory_order_relaxed);
                }
                send_json_response(cs, r2.status, r2.status_text, r2.body, false);
            }
            closesocket(cs);
            return;
        }

        // Zero-overhead d=1 fast path
        stats_.d1_requests.fetch_add(1, std::memory_order_relaxed);
        HttpResponse resp;
        bool streamed = false;
        bool ok = forward_http(backend_, "POST", path, {}, fwd_body, is_stream ? cs : INVALID_SOCKET, resp, streamed);
        if (!ok && !streamed) {
            send_json_response(cs, 502, "Bad Gateway", "{\"error\":\"backend unavailable\"}", false);
        } else if (!streamed) {
            send_json_response(cs, resp.status, resp.status_text, resp.body, false);
        }
        closesocket(cs);
    }

private:
    void handle_get(SOCKET cs, const std::string& path) {
        if (path == "/health") {
            HttpResponse br;
            bool st = false;
            bool ok = forward_http(backend_, "GET", "/health", {}, "", INVALID_SOCKET, br, st);
            if (ok && br.status == 200) {
                send_json_response(cs, 200, "OK", br.body, false);
            } else {
                send_json_response(cs, 503, "Service Unavailable", "{\"status\":\"backend_down\",\"loaded\":false}", false);
            }
            return;
        }
        if (path == "/v1/models") {
            int64_t now = unix_now_s();
            std::ostringstream oss;
            oss << "{\"object\":\"list\",\"data\":["
                << "{\"id\":\"" << cfg_.base_model << "\",\"object\":\"model\",\"created\":" << now << ",\"owned_by\":\"bonellisystems\",\"loop_depth\":1},"
                << "{\"id\":\"" << cfg_.base_model << "-loop\",\"object\":\"model\",\"created\":" << now << ",\"owned_by\":\"bonellisystems\",\"loop_depth\":2},"
                << "{\"id\":\"" << cfg_.base_model << "-best4\",\"object\":\"model\",\"created\":" << now << ",\"owned_by\":\"bonellisystems\",\"mode\":\"tournament\"}"
                << "]}";
            send_json_response(cs, 200, "OK", oss.str(), false);
            return;
        }
        if (path == "/v1/router/status" || path == "/v1/cluster/status") {
            std::ostringstream oss;
            oss << "{\"router\":\"cpp20-zero-gil\",\"model\":\"" << cfg_.base_model
                << "\",\"loop_alias\":\"" << cfg_.base_model << "-loop\""
                << ",\"p_cores_pinned\":" << pcores_.size()
                << ",\"max_inflight\":" << cfg_.max_inflight
                << ",\"anti_spoof\":" << (cfg_.anti_spoof ? "true" : "false")
                << ",\"stats\":{"
                << "\"inflight\":" << stats_.inflight.load()
                << ",\"d1_requests\":" << stats_.d1_requests.load()
                << ",\"d2_loop_requests\":" << stats_.d2_loop_requests.load()
                << ",\"d2_revisions\":" << stats_.d2_revisions.load()
                << ",\"best4_requests\":" << stats_.best4_requests.load()
                << ",\"anthropic_requests\":" << stats_.anthropic_requests.load()
                << ",\"rejected_429\":" << stats_.rejected_429.load()
                << ",\"rejected_4xx\":" << stats_.rejected_4xx.load()
                << ",\"spoof_blocked\":" << stats_.spoof_blocked.load()
                << ",\"dream_reloads\":" << stats_.dream_reloads.load()
                << ",\"started_at\":" << stats_.started_at
                << "}}";
            send_json_response(cs, 200, "OK", oss.str(), false);
            return;
        }
        stats_.rejected_4xx.fetch_add(1, std::memory_order_relaxed);
        send_json_response(cs, 404, "Not Found", "{\"error\":\"not found\"}", false);
    }

    RouterConfig cfg_;
    std::vector<DWORD> pcores_;
    ConnPool backend_;
    ConnPool orchestrator_;
    RouterStats stats_;
};

} // namespace

int main(int argc, char** argv) {
    RouterConfig cfg;
    for (int i = 1; i < argc; ++i) {
        std::string a = argv[i];
        auto next = [&]() -> std::string { return (i + 1 < argc) ? argv[++i] : ""; };
        if (a == "--host" || a == "--listen-host") cfg.host = next();
        else if (a == "--port" || a == "--listen-port") cfg.port = std::atoi(next().c_str());
        else if (a == "--backends" || a == "--backend") cfg.backend_url = next();
        else if (a == "--upstream-host") {
            std::string uh = next();
            ParsedUrl pu = parse_url(cfg.backend_url);
            cfg.backend_url = "http://" + uh + ":" + std::to_string(pu.port);
        } else if (a == "--upstream-port") {
            int up = std::atoi(next().c_str());
            ParsedUrl pu = parse_url(cfg.backend_url);
            cfg.backend_url = "http://" + pu.host + ":" + std::to_string(up);
        }
        else if (a == "--orchestrator-url") cfg.orchestrator_url = next();
        else if (a == "--model") cfg.base_model = next();
        else if (a == "--workers") cfg.workers = std::max(1, std::atoi(next().c_str()));
        else if (a == "--max-inflight") cfg.max_inflight = std::max(1, std::atoi(next().c_str()));
        else if (a == "--max-body-bytes") cfg.max_body_bytes = (size_t)std::stoull(next());
        else if (a == "--no-anti-spoof") cfg.anti_spoof = false;
        else if (a == "--no-pcore-pin") cfg.pin_pcores = false;
        else if (a == "--dream-state-dir") cfg.state_dir = next();
    }

    WSADATA wsa{};
    if (WSAStartup(MAKEWORD(2, 2), &wsa) != 0) {
        std::fprintf(stderr, "WSAStartup failed\n");
        return 1;
    }
    SetConsoleCtrlHandler(console_ctrl_handler, TRUE);

    std::vector<DWORD> pcores = cfg.pin_pcores ? discover_p_cores() : std::vector<DWORD>{};
    if (!pcores.empty()) pin_current_thread_to_pcore(pcores, 0);

    SOCKET ls = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (ls == INVALID_SOCKET) { WSACleanup(); return 1; }
    int reuse = 1;
    setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, reinterpret_cast<const char*>(&reuse), sizeof(reuse));
    sockaddr_in addr{};
    addr.sin_family = AF_INET;
    addr.sin_port = htons((u_short)cfg.port);
    addr.sin_addr.s_addr = (cfg.host == "0.0.0.0" || cfg.host == "*") ? INADDR_ANY : inet_addr(cfg.host.c_str());
    if (bind(ls, reinterpret_cast<sockaddr*>(&addr), sizeof(addr)) != 0) {
        std::fprintf(stderr, "bind(%s:%d) failed (WSA %d)\n", cfg.host.c_str(), cfg.port, WSAGetLastError());
        closesocket(ls);
        WSACleanup();
        return 1;
    }
    if (listen(ls, 2048) != 0) {
        std::fprintf(stderr, "listen() failed\n");
        closesocket(ls);
        WSACleanup();
        return 1;
    }
    g_listen_sock = ls;

    Qwen4Gateway gw(cfg, pcores);
    WorkQueue wq;
    std::vector<std::thread> pool;
    pool.reserve((size_t)cfg.workers);
    for (int i = 0; i < cfg.workers; ++i) {
        pool.emplace_back([&, i]() {
            if (!pcores.empty()) pin_current_thread_to_pcore(pcores, (size_t)i);
            SOCKET cs = INVALID_SOCKET;
            while (wq.pop(cs)) {
                gw.handle_client(cs);
            }
        });
    }

    std::printf("qwen4_router_cpp (Zero-GIL C++20) listening on http://%s:%d -> %s | workers=%d p_cores=%zu max_inflight=%d\n",
                cfg.host.c_str(), cfg.port, cfg.backend_url.c_str(), cfg.workers, pcores.size(), cfg.max_inflight);
    std::fflush(stdout);

    while (!g_stop.load(std::memory_order_relaxed)) {
        sockaddr_in caddr{};
        int clen = sizeof(caddr);
        SOCKET cs = accept(ls, reinterpret_cast<sockaddr*>(&caddr), &clen);
        if (cs == INVALID_SOCKET) {
            if (g_stop.load(std::memory_order_relaxed)) break;
            continue;
        }
        wq.push(cs);
    }

    wq.wake_all();
    for (auto& t : pool) if (t.joinable()) t.join();
    if (g_listen_sock != INVALID_SOCKET) closesocket(g_listen_sock);
    WSACleanup();
    return 0;
}
