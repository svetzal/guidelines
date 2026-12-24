#[tokio::main]
async fn main() -> std::io::Result<()> {
    let rates = load().await?;
    tokio::fs::write("copy.txt", rates).await
}

async fn load() -> std::io::Result<String> {
    std::fs::read_to_string("rates.txt")
}
