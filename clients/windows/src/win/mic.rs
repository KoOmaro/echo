//! Echo: the microphone for Live mode, through WASAPI (shared mode, the
//! default capture device). Windows converts to what the protocol carries,
//! PCM16 mono at 24 kHz, so nothing is resampled here. Opened only while
//! Live mode is on; Windows shows its microphone-in-use icon meanwhile.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::{Receiver, Sender, channel};
use std::thread::JoinHandle;
use std::time::Duration;

use freefall_client_core::backend::Microphone;
use windows::Win32::Media::Audio::{
    AUDCLNT_BUFFERFLAGS_SILENT, AUDCLNT_SHAREMODE_SHARED, AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM,
    AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY, IAudioCaptureClient, IAudioClient, IMMDeviceEnumerator,
    MMDeviceEnumerator, WAVE_FORMAT_PCM, WAVEFORMATEX, eCapture, eConsole,
};
use windows::Win32::System::Com::{CLSCTX_ALL, COINIT_MULTITHREADED, CoCreateInstance, CoInitializeEx, CoUninitialize};

pub const RATE: u32 = 24_000;

#[derive(Default)]
pub struct WinMic {
    speaker: Option<super::speaker::Speaker>,
    rx: Option<Receiver<Vec<u8>>>,
    stop: Arc<AtomicBool>,
    thread: Option<JoinHandle<()>>,
}

impl WinMic {
    pub fn new() -> WinMic {
        WinMic::default()
    }
}

impl Microphone for WinMic {
    fn start(&mut self) -> Result<(), String> {
        if self.thread.is_some() {
            return Ok(());
        }
        let (tx, rx) = channel();
        let (ready_tx, ready_rx) = channel();
        self.stop = Arc::new(AtomicBool::new(false));
        let stop = self.stop.clone();
        let thread = std::thread::Builder::new()
            .name("freefall-mic".into())
            .spawn(move || {
                // SAFETY: COM on this thread only; every pointer stays in capture().
                let r = unsafe { capture(&tx, &stop, &ready_tx) };
                if let Err(e) = r {
                    let _ = ready_tx.send(Err(e));
                }
            })
            .map_err(|e| format!("microphone: no thread ({e})"))?;
        match ready_rx.recv_timeout(Duration::from_secs(5)) {
            Ok(Ok(())) => {
                self.rx = Some(rx);
                self.thread = Some(thread);
                Ok(())
            }
            Ok(Err(e)) => {
                let _ = thread.join();
                Err(e)
            }
            Err(_) => {
                self.stop.store(true, Ordering::Relaxed);
                Err("the microphone did not start".into())
            }
        }
    }

    fn read(&mut self) -> Vec<u8> {
        let mut out = Vec::new();
        if let Some(rx) = &self.rx {
            while let Ok(chunk) = rx.try_recv() {
                out.extend_from_slice(&chunk);
            }
        }
        out
    }

    fn play_voice(&mut self, pcm: &[u8]) {
        if self.speaker.is_none() {
            self.speaker = super::speaker::Speaker::start();
        }
        if let Some(s) = &self.speaker {
            s.play(pcm);
        }
    }

    fn flush_voice(&mut self) {
        if let Some(s) = &self.speaker {
            s.flush();
        }
    }

    fn stop(&mut self) {
        self.speaker = None;
        self.stop.store(true, Ordering::Relaxed);
        if let Some(t) = self.thread.take() {
            let _ = t.join();
        }
        self.rx = None;
    }
}

impl Drop for WinMic {
    fn drop(&mut self) {
        self.stop();
    }
}

unsafe fn capture(tx: &Sender<Vec<u8>>, stop: &AtomicBool, ready: &Sender<Result<(), String>>) -> Result<(), String> {
    unsafe {
        let _ = CoInitializeEx(None, COINIT_MULTITHREADED);
        let r = (|| {
            let devices: IMMDeviceEnumerator =
                CoCreateInstance(&MMDeviceEnumerator, None, CLSCTX_ALL).map_err(|e| format!("microphone: {e}"))?;
            let device = devices
                .GetDefaultAudioEndpoint(eCapture, eConsole)
                .map_err(|_| "no microphone is connected".to_string())?;
            let client: IAudioClient = device
                .Activate(CLSCTX_ALL, None)
                .map_err(|e| format!("microphone: {e}"))?;
            let format = WAVEFORMATEX {
                wFormatTag: WAVE_FORMAT_PCM as u16,
                nChannels: 1,
                nSamplesPerSec: RATE,
                nAvgBytesPerSec: RATE * 2,
                nBlockAlign: 2,
                wBitsPerSample: 16,
                cbSize: 0,
            };
            client
                .Initialize(
                    AUDCLNT_SHAREMODE_SHARED,
                    AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM | AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY,
                    1_000_000, // 100 ms buffer, in 100 ns units
                    0,
                    &format,
                    None,
                )
                .map_err(|e| format!("microphone: {e}"))?;
            let reader: IAudioCaptureClient = client.GetService().map_err(|e| format!("microphone: {e}"))?;
            client.Start().map_err(|e| format!("microphone: {e}"))?;
            let _ = ready.send(Ok(()));
            while !stop.load(Ordering::Relaxed) {
                std::thread::sleep(Duration::from_millis(10));
                while reader.GetNextPacketSize().map_err(|e| format!("microphone: {e}"))? > 0 {
                    let mut data = std::ptr::null_mut();
                    let (mut frames, mut flags) = (0u32, 0u32);
                    reader
                        .GetBuffer(&mut data, &mut frames, &mut flags, None, None)
                        .map_err(|e| format!("microphone: {e}"))?;
                    let bytes = frames as usize * 2;
                    let chunk = if flags & AUDCLNT_BUFFERFLAGS_SILENT.0 as u32 != 0 || data.is_null() {
                        vec![0; bytes]
                    } else {
                        std::slice::from_raw_parts(data, bytes).to_vec()
                    };
                    let _ = reader.ReleaseBuffer(frames);
                    if tx.send(chunk).is_err() {
                        stop.store(true, Ordering::Relaxed);
                        break;
                    }
                }
            }
            let _ = client.Stop();
            Ok(())
        })();
        CoUninitialize();
        r
    }
}

/// Echo, for tests: a "microphone" that plays a WAV file (PCM16 mono 24 kHz)
/// in real time, then silence, so Live mode can be timed with the same
/// spoken request every run. Set ECHO_MIC_WAV to the file's path.
pub struct WavMic {
    pcm: Vec<u8>,
    started: Option<std::time::Instant>,
    sent: usize,
}

impl WavMic {
    pub fn open(path: &str) -> Result<WavMic, String> {
        let bytes = std::fs::read(path).map_err(|e| format!("ECHO_MIC_WAV: {e}"))?;
        let fmt = bytes
            .windows(4)
            .position(|w| w == b"fmt ")
            .ok_or("ECHO_MIC_WAV: not a WAV file")?;
        let (channels, rate, bits) = (
            u16::from_le_bytes([bytes[fmt + 10], bytes[fmt + 11]]),
            u32::from_le_bytes([bytes[fmt + 12], bytes[fmt + 13], bytes[fmt + 14], bytes[fmt + 15]]),
            u16::from_le_bytes([bytes[fmt + 22], bytes[fmt + 23]]),
        );
        if (channels, rate, bits) != (1, RATE, 16) {
            return Err(format!(
                "ECHO_MIC_WAV must be 16-bit mono 24 kHz, not {bits}-bit {channels} ch {rate} Hz"
            ));
        }
        let data = bytes
            .windows(4)
            .position(|w| w == b"data")
            .ok_or("ECHO_MIC_WAV: no data")?
            + 8;
        Ok(WavMic {
            pcm: bytes[data..].to_vec(),
            started: None,
            sent: 0,
        })
    }
}

impl Microphone for WavMic {
    fn start(&mut self) -> Result<(), String> {
        self.started = Some(std::time::Instant::now());
        Ok(())
    }
    fn read(&mut self) -> Vec<u8> {
        let Some(t) = self.started else { return Vec::new() };
        let due = (t.elapsed().as_secs_f64() * RATE as f64) as usize * 2;
        let out: Vec<u8> = (self.sent..due)
            .map(|i| self.pcm.get(i).copied().unwrap_or(0))
            .collect();
        self.sent = due.max(self.sent);
        out
    }
    fn stop(&mut self) {
        self.started = None;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Manual: opens the real microphone for 2 s and prints how much came
    /// and how loud it was. cargo test -p freefall-windows mic -- --ignored --nocapture
    #[test]
    #[ignore]
    fn print_two_seconds_of_the_microphone() {
        let mut m = WinMic::new();
        m.start().unwrap();
        std::thread::sleep(Duration::from_secs(2));
        let pcm = m.read();
        m.stop();
        let samples: Vec<i16> = pcm.chunks_exact(2).map(|b| i16::from_le_bytes([b[0], b[1]])).collect();
        let peak = samples.iter().map(|s| s.unsigned_abs()).max().unwrap_or(0);
        let rms = (samples.iter().map(|&s| (s as f64).powi(2)).sum::<f64>() / samples.len().max(1) as f64).sqrt();
        eprintln!(
            "{} samples ({:.2} s at 24 kHz), peak {peak}, rms {rms:.0}",
            samples.len(),
            samples.len() as f64 / RATE as f64
        );
        assert!(samples.len() as u32 > RATE);
    }
}
