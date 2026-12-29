include!("main.rs");

#[no_mangle]
pub extern "C" fn run_probe() -> i32 {
    i32::from(std::panic::catch_unwind(main).is_ok())
}
