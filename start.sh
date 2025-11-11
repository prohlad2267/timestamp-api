#!/bin/bash

echo "Starting Image Processor Backend..."
echo "Installing dependencies..."
pip install -r requirements.txt

echo ""
echo "Starting FastAPI server on http://localhost:8000"
python main.py
