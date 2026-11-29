# Contributing

Thanks for helping improve Awaken.

- **Found a bug?** [Open an issue](https://github.com/twicestruck/decky-awaken/issues/new/choose) and include the log from `~/homebrew/logs/awaken/` on your Steam Deck. It contains your PCs' names and MAC addresses and your Tailscale device names, so remove anything you'd rather not share.
- **Have an idea?** Open an issue to discuss it before starting a large change.
- **Sending a fix?** See [docs/development.md](docs/development.md) for setup, tests and the project layout. Please run the tests and linters before opening a pull request.

Awaken has one rule that shapes every change: **nothing gets installed on the PC.** Features should work with what PCs already have built in.

In tests, docs and screenshots, use made-up values, never details from your own network: names like `DESKTOP-ABC1234`, MAC addresses like `1A:2B:3C:4D:5E:6F`, and addresses like `192.168.1.20`.
