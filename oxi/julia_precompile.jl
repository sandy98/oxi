# Precompile workload for `oxibuild --julia` (PackageCompiler.create_sysimage).
# Exercises the stdlib + JSON + PythonCall hot paths used by `oxi/server.jl`
# so cold-start JIT latency drops from ~6-10s to <1s while keeping `server.jl`
# dynamically editable without rebuilding the sysimage.

using Sockets
using Dates
using SHA
using Base64
using JSON
using PythonCall

# 1. JSON serialization / parsing hot paths (ASGI IPC metadata)
let sample = Dict{Symbol, Any}(
    :version => "2.5.0",
    :method => "GET",
    :path => "/health",
    :raw_path => "/health",
    :query_string => "a=1&b=2",
    :protocol => "HTTP/1.1",
    :headers => Dict{String, Any}("Host" => "127.0.0.1", "Connection" => "close"),
    :body => "",
)
    encoded = JSON.json(sample)
    _ = JSON.parse(encoded)
end

# 2. Crypto / Base64 / Dates formatting hot paths
let digest = sha1("oxi-precompile-key")
    _ = base64encode(digest)
    _ = Dates.format(now(), "dd/uuu/yyyy:HH:MM:SS")
end

# 3. PythonCall bridge hot paths (sys, socket, struct, json, pybytes, pyconvert)
let py_sys = pyimport("sys"),
    py_socket = pyimport("socket"),
    py_struct = pyimport("struct"),
    py_json = pyimport("json")
    _ = pyconvert(String, py_sys.version)
    _ = pybytes(codeunits("GET / HTTP/1.1\r\n\r\n"))
    _ = py_struct.pack("i", Cint(0))
    _ = py_json.dumps(pydict(ok = true))
    _ = py_socket.AF_UNIX
end

# 4. Loopback TCP accept / read / write / close hot paths
let srv = Sockets.TCPServer()
    Sockets.bind(srv, Sockets.IPv4("127.0.0.1"), 0, reuseaddr=true)
    Sockets.listen(srv)
    _, port = Sockets.getsockname(srv)
    t = @async begin
        sock = Sockets.accept(srv)
        try
            _ = readline(sock, keep=true)
            write(sock, "HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
            flush(sock)
        finally
            close(sock)
        end
    end
    client = Sockets.connect(Sockets.IPv4("127.0.0.1"), Int(port))
    try
        write(client, "GET / HTTP/1.1\r\nHost: localhost\r\n\r\n")
        flush(client)
        _ = read(client, String)
    finally
        close(client)
        wait(t)
        close(srv)
    end
end
