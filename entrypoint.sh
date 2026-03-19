#!/usr/bin/env bash
python3 app.py
python3 -m gunicorn -b 0.0.0.0:8000 app:app