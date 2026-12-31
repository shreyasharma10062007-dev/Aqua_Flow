# AquaFlow — Smart Water Planning

A simple, friendly web app to track daily water supply and usage, catch shortages early, and plan fair distribution across areas.

---

## Quick Start

```powershell
python -m backend.server 8000
```
Then open **http://localhost:8000** in your browser (or double-click `start.bat` on Windows).

No extra installs needed — runs on Python 3.10+ standard library, SQLite, and vanilla HTML/CSS/JS with custom SVG charts.

---

## What It Does

1. **Dashboard** — See today's water status at a glance with a clear headline, 3 key numbers, an interactive distribution map, simple area cards, and a supply vs usage trend chart.
2. **Plan Supply** — Test *Normal Day*, *Hot Day (+15% use)*, or *Low Supply (-12%)* scenarios, adjust suggested water amounts per area, and save your plan. Review and mark open alerts as done.
3. **Add Data** — Log daily readings manually or upload a CSV file with instant plain-English validation checks. Export records to CSV or inspect missing/unusual entries anytime.

## Folder Structure

```
Aqua/
├── backend/
│   ├── analytics.py     # Validation, trends, early warnings & allocation suggestions
│   ├── db.py            # SQLite database setup & sample 21-day records
│   └── server.py        # Local API & web server
├── data/
│   └── sample_water_data.csv
├── frontend/
│   ├── index.html
│   ├── css/styles.css
│   └── js/
│       ├── api.js
│       ├── charts.js
│       └── app.js
└── start.bat
```
