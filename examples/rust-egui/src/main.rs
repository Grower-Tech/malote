use eframe::egui;

fn main() -> eframe::Result {
    if std::env::args().any(|a| a == "--version") {
        println!("rust-hello {}", env!("CARGO_PKG_VERSION"));
        return Ok(());
    }
    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default().with_inner_size([480.0, 240.0]),
        ..Default::default()
    };
    eframe::run_simple_native("Olá do malote", options, |ctx, _frame| {
        egui::CentralPanel::default().show(ctx, |ui| {
            ui.heading("Olá do malote");
            ui.label("Rust + egui");
        });
    })
}
