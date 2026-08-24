from dotenv import load_dotenv

load_dotenv()

from src.presentation.app import create_app

app = create_app()