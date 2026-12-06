# Running the model in VS Code (Windows, Mac or Linux)

No terminal commands needed. Everything below happens in VS Code's menus.

## One-time setup

1. **Install Python 3.13** from <https://www.python.org/downloads/>. Python 3.12 or 3.14 also work (but not 3.14.1). On Windows, tick **Add python.exe to PATH** in the installer.
2. **Open the project folder** (the one with `app.py`) in VS Code: **File → Open Folder**. If VS Code offers to install the recommended Python extensions, accept.
3. **Create the environment.** Press **Ctrl+Shift+P** (**Cmd+Shift+P** on Mac), type **Create Environment**, and choose **Python: Create Environment**. Pick **Venv**, then the Python you installed, then tick **requirements.txt**. VS Code makes a `.venv` folder and installs everything. The first time takes a few minutes.

## Running it

Open the **Run and Debug** panel (**Ctrl+Shift+D**, or **Cmd+Shift+D** on Mac), pick a configuration from the list at the top, and press the green ▶.

- **Dashboard**: opens the dashboard in your browser at <http://localhost:8765>. Stop it with the red square in VS Code. Opening `app.py` and pressing the editor's ▶ Run button works too.
- **Experiment (all k, both valuations)**: runs every k and both valuations for 200 seeds, then saves `runs.csv`, `firms.csv` and `outcomes_by_k.png` in a `results` folder. Start it with **Ctrl+F5** (run without debugging); it takes a minute or two.
- **Single run (main.py)**: prints one run's start, the end of the investment phase and the shock.

## Using the dashboard

- The model's settings are in the left sidebar. A change takes effect when you press **Reset**.
- ▶ plays and **Step** moves forward. Steps 1 to 50 are the investment phase, step 51 is the shock, and then the run stops.
- To skip ahead, set **Render Interval** to 50: one **Step** jumps to the end of the investment phase, and the next applies the shock.
- The firm table is on the dashboard's second page.

## If something goes wrong

- **"No module named mesa"** (or solara, networkx): VS Code is using a different Python. Press **Ctrl+Shift+P**, choose **Python: Select Interpreter**, and pick the one marked `.venv`.
- **Installing requirements fails**: check the Python version shown in VS Code's bottom bar. It needs 3.12 or newer. On a Mac, macOS 12 or newer (Apple chip) or 14 or newer (Intel).
- **"Address already in use"**: a dashboard is already running. Stop it with the red square, or close its terminal, and start again.
- **The dashboard shows old behaviour after you update the code**: stop it and start it again.
