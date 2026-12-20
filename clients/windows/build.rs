//! Embeds the Echo icon in echo.exe, so the taskbar, Start menu and pins show
//! it. Uses the Windows SDK's rc.exe; without one the app builds with no icon.

use std::path::{Path, PathBuf};
use std::process::Command;

fn rc_exe() -> Option<PathBuf> {
    let kits = Path::new(r"C:\Program Files (x86)\Windows Kits\10\bin");
    let mut versions: Vec<PathBuf> = std::fs::read_dir(kits).ok()?.flatten().map(|e| e.path()).collect();
    versions.sort();
    versions
        .into_iter()
        .rev()
        .map(|v| v.join("x64").join("rc.exe"))
        .find(|p| p.exists())
}

fn main() {
    let res_dir = Path::new("src/bin/echo/res");
    println!("cargo:rerun-if-changed=src/bin/echo/res/echo.rc");
    println!("cargo:rerun-if-changed=src/bin/echo/res/echo.ico");
    if std::env::var("CARGO_CFG_TARGET_ENV").as_deref() != Ok("msvc") {
        return;
    }
    let Some(rc) = rc_exe() else {
        println!("cargo:warning=rc.exe not found: echo.exe builds without its icon");
        return;
    };
    let out = PathBuf::from(std::env::var("OUT_DIR").unwrap()).join("echo.res");
    let ok = Command::new(rc)
        .args(["/nologo", "/fo"])
        .arg(&out)
        .arg(res_dir.join("echo.rc"))
        .status()
        .map(|s| s.success())
        .unwrap_or(false);
    if ok {
        println!("cargo:rustc-link-arg-bin=echo={}", out.display());
    } else {
        println!("cargo:warning=rc.exe failed: echo.exe builds without its icon");
    }
}
