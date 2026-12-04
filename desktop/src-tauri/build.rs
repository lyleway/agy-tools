// [INPUT]
// - windows-app-manifest.xml (POS: Windows 应用清单)
// [OUTPUT]
// - main: 构建脚本入口
// [POS] 构建脚本。生成 Tauri 上下文与资源；MSVC 目标由链接器把应用清单嵌入每个可执行映像，
//       使单元测试程序也能加载 Common Controls v6。

use std::env;
use std::path::PathBuf;

use tauri_build::{Attributes, WindowsAttributes};

fn main() {
    let attributes = if targets_msvc() {
        embed_manifest();
        // The manifest comes from the linker below; the resource must not carry a second one.
        Attributes::new().windows_attributes(WindowsAttributes::new_without_app_manifest())
    } else {
        Attributes::new()
    };
    if let Err(error) = tauri_build::try_build(attributes) {
        println!("{error:#}");
        std::process::exit(1);
    }
}

/// Whether the build targets Windows with the MSVC linker. A build script runs on the host, so the
/// target comes from Cargo's environment rather than from `cfg!`.
fn targets_msvc() -> bool {
    env::var("CARGO_CFG_TARGET_OS").is_ok_and(|os| os == "windows")
        && env::var("CARGO_CFG_TARGET_ENV").is_ok_and(|abi| abi == "msvc")
}

/// Has the linker embed the application manifest into every executable image.
///
/// Before 2.8, tauri-build links its Windows resource, manifest included, into binaries only. A
/// test program that links Tauri would then run without Common Controls v6 and fail to start with
/// `STATUS_ENTRYPOINT_NOT_FOUND`, because `TaskDialogIndirect` is only exported by that version.
/// From 2.8 the resource goes into every target; then this function, the manifest file and the
/// `new_without_app_manifest` call in `main` can all go.
fn embed_manifest() {
    let dir = env::var_os("CARGO_MANIFEST_DIR").expect("cargo sets CARGO_MANIFEST_DIR");
    let manifest = PathBuf::from(dir).join("windows-app-manifest.xml");
    println!("cargo:rerun-if-changed={}", manifest.display());
    println!("cargo:rustc-link-arg=/MANIFEST:EMBED");
    println!("cargo:rustc-link-arg=/MANIFESTINPUT:{}", manifest.display());
}
