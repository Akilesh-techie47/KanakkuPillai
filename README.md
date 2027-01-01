# KanakkuPillai

**An early-stage, MIT-licensed open-source billing and inventory workspace for small vendors and small businesses.**

KanakkuPillai aims to make everyday shop operations more accessible, especially for independent retailers and businesses with intermittent internet access. It brings together an offline-first desktop workspace, a standalone Android billing app, and a paired owner companion.

[Project website](https://kanakkupillai-u9a2.onrender.com/) · [Android early-access downloads](https://github.com/Akilesh-techie47/KanakkuPillai-downloads/releases)

## What is in this repository?

| Component | Directory | Status |
| --- | --- | --- |
| Windows desktop | desktop/windows | RC18 source candidate; packaging and security verification pending |
| Linux desktop | desktop/linux | RC18 source candidate; packaging and security verification pending |
| KanakkuPillai Mobile | mobile | Android 0.14.5 early access (build 21) |
| KanakkuPillai Assistant | assistant | Android 1.0.0 early access (build 21), paired owner companion |
| Project website | website | Public informational website source |

The desktop uses Python, Tkinter/CustomTkinter and SQLite, with a local shop-service boundary. The Android apps use Flutter/Dart and native Android code. The website uses HTML, CSS and JavaScript.

Core workflows include billing, product and stock operations, purchasing, reports, and account and role management, with availability varying by edition. The Assistant is distinct from the standalone Mobile app.

## Our mission and roadmap

Small businesses deserve reliable tools without expensive infrastructure. We are opening the project early so developers, shop owners and community contributors can help make it more useful and accessible.

Planned work (not yet released):
- AI-assisted product and inventory entry from labels and images.
- Image recognition and OCR for receipts, invoices and product packaging, with explicit human confirmation.
- Assistive multilingual workflows and accessibility improvements.
- Better reporting, security, recovery, performance, and cross-platform release testing.

AI suggestions must remain optional and reviewable; the app should not silently change billing, stock or accounting records. Protect customer and shop information and support offline workflows wherever possible.

## Getting started

See [BUILDING.md](BUILDING.md) for development prerequisites and platform-specific entry points. No signing keys, shop databases, customer information, credentials, private pairing data or build artifacts are included. Use synthetic data and an isolated workspace.

This is an early-access developer release, not a commercial readiness, tax-compliance, security-certification or feature-parity claim. The latest desktop binaries are not yet released; do not bypass outstanding dependency and signing checks. The downloadable Android builds are for early-access evaluation with sample data.

## Contribute

See [CONTRIBUTING.md](CONTRIBUTING.md) and [SECURITY.md](SECURITY.md). We welcome substantive improvements, bug reports, accessibility feedback, and reproducible tests.

## License

Project-owned source, documentation and original artwork are distributed under the [MIT License](LICENSE). Third-party dependencies and the Gradle wrapper retain their respective licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). No rights to third-party trademarks are granted by the code license.

