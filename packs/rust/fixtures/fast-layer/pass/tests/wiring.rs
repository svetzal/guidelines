use std::fs;

use counter::hours::HourStore;
use counter::store::FileStore;

#[test]
#[ignore = "integration: the file system"]
fn what_is_written_is_read_back() {
    let folder = std::env::temp_dir().join(format!("counter-{}", std::process::id()));
    fs::create_dir_all(&folder).unwrap();
    let store = FileStore { folder };
    store.write("hours", "9-17");
    assert_eq!(store.read_to_string("hours").as_deref(), Some("9-17"));
}
