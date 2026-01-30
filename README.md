# API Regression Tester (JSON)

A lightweight Python CLI that records a baseline JSON response from an API endpoint and compares future responses against that baseline. Outputs a structured regression report to help detect breaking changes.

## What This Demonstrates
- API testing and regression mindset
- Python CLI tooling and clean code structure
- JSON diffing for nested objects/lists
- Report generation for debugging workflows

## Tech Stack
- Python 3
- requests

## Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

