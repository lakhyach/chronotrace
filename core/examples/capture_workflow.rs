use chronotrace_core::capture::{CaptureConfig, CaptureRecorder};
use std::fs::File;
use std::io::{self, BufRead, BufReader, Read, Write};
use std::net::{SocketAddr, TcpListener, TcpStream};
use std::path::PathBuf;
use std::thread;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let path = std::env::args_os()
        .nth(1)
        .map(PathBuf::from)
        .unwrap_or_else(|| PathBuf::from("capture.jsonl"));
    let sink = File::create(&path)?;
    let recorder = CaptureRecorder::new(
        CaptureConfig::new("capture-example-001", "example-agent"),
        sink,
    )?;

    let listener = TcpListener::bind("127.0.0.1:0")?;
    let address = listener.local_addr()?;
    let server = thread::spawn(move || serve_one_health_request(listener));
    let response = recorder.record_operation("http.get", || http_get(address));
    let server_result = server
        .join()
        .map_err(|_| io::Error::other("local fixture server panicked"))?;
    let response = response.map_err(|error| {
        io::Error::other(format!(
            "local HTTP client failed: {error}; server: {server_result:?}"
        ))
    })?;
    server_result?;
    println!(
        "local HTTP request returned {}; response body was not recorded",
        response.status
    );

    let stats = recorder.close()?;
    println!(
        "wrote {} events ({} dropped) to {}",
        stats.events_written,
        stats.dropped_events,
        path.display()
    );
    Ok(())
}

struct HttpResponse {
    status: u16,
}

fn http_get(address: SocketAddr) -> io::Result<HttpResponse> {
    let mut stream = TcpStream::connect(address)?;
    write!(
        stream,
        "GET /health HTTP/1.1\r\nHost: {address}\r\nConnection: close\r\n\r\n"
    )?;
    let mut response = String::new();
    stream.read_to_string(&mut response)?;
    let status = response
        .lines()
        .next()
        .and_then(|line| line.split_whitespace().nth(1))
        .and_then(|status| status.parse::<u16>().ok())
        .ok_or_else(|| io::Error::new(io::ErrorKind::InvalidData, "invalid HTTP status line"))?;
    Ok(HttpResponse { status })
}

fn serve_one_health_request(listener: TcpListener) -> io::Result<()> {
    let (mut stream, _) = listener.accept()?;
    {
        let mut reader = BufReader::new(&mut stream);
        let mut line = String::new();
        loop {
            line.clear();
            if reader.read_line(&mut line)? == 0 || line == "\r\n" {
                break;
            }
        }
    }
    stream.write_all(
        b"HTTP/1.1 200 OK\r\nContent-Length: 11\r\nConnection: close\r\n\r\nhello world",
    )?;
    stream.flush()
}
