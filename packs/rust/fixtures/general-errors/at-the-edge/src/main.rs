fn main() -> anyhow::Result<()> {
    println!("{}", parcels::rate(3)?);
    Ok(())
}
