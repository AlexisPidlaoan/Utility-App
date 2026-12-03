import logging

from env import load_env
from ui.window import App

if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    load_env()                  # reads .env (API keys); done here so the tests never load your real keys
    App().mainloop()
