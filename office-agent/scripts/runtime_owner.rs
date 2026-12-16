// Measurement only. Two FIFO lanes, one outstanding lease per lane.
// The worker command and PDF path come from the synthetic test driver.
use std::ffi::OsString;
use std::io::{self, BufRead, BufReader, Write};
use std::process::{Child, ChildStdout, Command, Stdio};

struct Lane {
    child: Child,
    output: BufReader<ChildStdout>,
}

impl Lane {
    fn start(args: &[OsString]) -> Self {
        let mut child = Command::new(&args[0])
            .args(&args[1..])
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .spawn()
            .expect("start Python worker");
        let output = BufReader::new(child.stdout.take().unwrap());
        Self { child, output }
    }

    fn stop(&mut self) {
        drop(self.child.stdin.take());
        assert!(self.child.wait().unwrap().success());
    }
}

impl Drop for Lane {
    fn drop(&mut self) {
        if self.child.try_wait().ok().flatten().is_none() {
            let _ = self.child.kill();
            let _ = self.child.wait();
        }
    }
}

fn main() -> io::Result<()> {
    let args: Vec<_> = std::env::args_os().skip(1).collect();
    let mut lanes = [Lane::start(&args), Lane::start(&args)];
    let mut last = 0;
    let mut reply = io::stdout().lock();
    for line in io::stdin().lock().lines() {
        let line = line?;
        let mut fields = line.split_whitespace();
        let lease: u64 = fields.next().unwrap().parse().unwrap();
        assert!(lease > last);
        last = lease;
        let count = fields.next().unwrap().parse::<usize>().unwrap().min(8);
        let die = fields.next().unwrap();
        let active = count.min(lanes.len());
        for (i, lane) in lanes[..active].iter_mut().enumerate() {
            let pipe = lane.child.stdin.as_mut().unwrap();
            writeln!(pipe, "{lease}:{i} {} {die}", (count + 1 - i) / 2)?;
            pipe.flush()?;
        }
        let mut batch = Vec::new();
        for (i, lane) in lanes[..active].iter_mut().enumerate() {
            let mut line = String::new();
            if lane.output.read_line(&mut line)? == 0 {
                assert!(die == "1" && count == 1);
                assert_eq!(lane.child.wait()?.code(), Some(73));
                *lane = Lane::start(&args);
                batch.push("lost".to_owned());
                break;
            }
            assert!(line.starts_with(&format!("{lease}:{i} ")));
            batch.push(line.trim_end().to_owned());
        }
        writeln!(reply, "{lease} {}", batch.join("\t"))?;
        reply.flush()?;
    }
    for lane in &mut lanes {
        lane.stop();
    }
    Ok(())
}
