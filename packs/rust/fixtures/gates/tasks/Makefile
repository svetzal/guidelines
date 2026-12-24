.PHONY: check
check: format
	cargo lint
	cargo test
	cargo doc --no-deps

format:
	cargo fmt --all --check
