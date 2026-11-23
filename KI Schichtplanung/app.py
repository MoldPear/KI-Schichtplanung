"""Start: python -m streamlit run app.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent/'src'))
from restaurant_planning.ui.dashboard import main

main()
