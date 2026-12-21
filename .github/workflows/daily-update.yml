name: Daily Data Update

on:
  schedule:
    # Daily at 06:00 AM PST / 14:00 UTC (note: shifts 1 hour during PDT)
    - cron: "0 14 * * *"
  workflow_dispatch:
    # Lets you trigger a test run manually from the Actions tab

permissions:
  contents: write

concurrency:
  group: daily-data-update
  cancel-in-progress: false

jobs:
  update:
    runs-on: ubuntu-latest
    timeout-minutes: 5

    steps:
      - name: Checkout repository
        uses: actions/checkout@v7

      - name: Set up Python
        uses: actions/setup-python@v7
        with:
          python-version: "3.12"

      - name: Run Gemini data updater
        env:
          GEMINI_API_KEY: ${{ secrets.GEMINI_API_KEY }}
          GEMINI_MODEL: gemini-3.5-flash-lite
          WATCHLIST: ${{ vars.WATCHLIST }}
        run: python scripts/update_data.py

      - name: Commit and push updated data.json
        run: |
          git config user.name "github-actions[bot]"
          git config user.email "41898282+github-actions[bot]@users.noreply.github.com"

          if git diff --quiet -- data.json && [ -z "$(git ls-files --others --exclude-standard data.json)" ]; then
            echo "No changes to data.json; skipping commit."
            exit 0
          fi

          git add data.json
          git commit -m "chore: update data.json"
          git push
