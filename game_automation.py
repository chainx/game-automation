import time
import sys
import copy
from pynput.keyboard import Key, Controller, Listener
import pyautogui
from PIL import Image

if sys.platform.startswith("linux"):
    from ewmh import EWMH
    ewmh = EWMH()
else:
    ewmh = None
keyboard = Controller()

class game_automation:
    default_logging_fields = {
        "executing": ("execute_script",),
        "desynced": ("has_desynced",),
    }

    def __init__(self, state_defaults=None, state_choices=None):
        self.execution_key = Key.f10
        self.reload_key = Key.f3
        self.print_game_state_at_end = False
        self.execute_script = False
        self.stop_reason = ""
        self.has_desynced = False
        self.has_previously_desynced = False
        self.count = 0 # Counts number of cycles executed
        self.keys_to_hold = []
        self.keys_not_reset_after_desync = []
        self.state_defaults = copy.deepcopy(state_defaults or {})
        self.state_choices = copy.deepcopy(state_choices or {})
        for name, choices in self.state_choices.items():
            if name not in self.state_defaults or not isinstance(choices, (list, tuple)) or not choices:
                raise ValueError(f"Choices require a declared setting and a non-empty list or tuple: {name}")
            if any(type(choice) not in (str, int, float, bool) for choice in choices):
                raise ValueError(f"Choices must be strings, numbers or booleans: {name}")
            if len(set(map(str, choices))) != len(choices):
                raise ValueError(f"Choices must have unique display values: {name}")
            if not any(type(choice) is type(self.state_defaults[name]) and choice == self.state_defaults[name]
                       for choice in choices):
                raise ValueError(f"Default must be one of the choices: {name}")
        for name, value in self.state_defaults.items():
            if not isinstance(name, str) or not name.isidentifier() or name.startswith("_") or hasattr(self, name):
                raise ValueError(f"Invalid or reserved state variable: {name}")
            setattr(self, name, copy.deepcopy(value))

    def on_task_finished(self, callback):
        """Register a one-shot callback receiving a failure reason or None."""
        self._task_finished_callback = callback

    def start_task_diagnostics(self, label, logging_fields=None, **context):
        """Buffer selected attribute/dictionary paths for failure-only logging.

        logging_fields extends or overrides the game's default_logging_fields.
        Example: logging_fields={"items": ("inventory", "Meat")}.
        Call record_task_state at useful checkpoints and _finish_task on completion.
        """
        self._task_diagnostics = {
            "label": label,
            "logging_fields": copy.deepcopy({**self.default_logging_fields, **(logging_fields or {})}),
            "context": copy.deepcopy(context),
            "started": time.monotonic(), "snapshots": [],
        }

    def record_task_state(self, stage):
        """Snapshot cached state without additional game reads or output."""
        diagnostics = getattr(self, "_task_diagnostics", None)
        if diagnostics is None:
            return
        snapshot = {"stage": stage, "elapsed": round(time.monotonic() - diagnostics["started"], 3)}
        for label, path in diagnostics["logging_fields"].items():
            value = self
            for key in path:
                value = value.get(key) if isinstance(value, dict) else getattr(value, key, None)
            snapshot[label] = copy.deepcopy(value)
        diagnostics["snapshots"].append(snapshot)

    def _finish_task(self, reason=None):
        """Finish diagnostics and callbacks exactly once for any task."""
        diagnostics = getattr(self, "_task_diagnostics", None)
        callback = getattr(self, "_task_finished_callback", None)
        self._task_finished_callback = None
        self._allow_already_arrived = False
        try:
            if diagnostics is not None and reason is not None:
                self.record_task_state("failure")
                print(f"[{diagnostics['label']} failure] {reason}; "
                      f"context={diagnostics['context']}; "
                      f"elapsed={time.monotonic() - diagnostics['started']:.3f}s", flush=True)
                for snapshot in diagnostics["snapshots"]:
                    print(f"  {snapshot}", flush=True)
        finally:
            self._task_diagnostics = None
        if callback is not None:
            callback(reason)

    def main(self): 
        pass # Overwritten by parent class

    def print_game_state(self):
        pass # Overwritten by parent class

    def on_press(self, key):
        if key == self.execution_key:
            self.execute_script = not self.execute_script

    def run_automations(self, functions):
        """Open a selector for bound automation methods and their keyword arguments."""
        from gui import AutomationGUI
        AutomationGUI(self, functions).run()

    def run_script(self, keys_to_hold=None, *, automation=None, kwargs=None,
                   stop_event=None, listen=True):
        if keys_to_hold is not None:
            self.keys_to_hold = keys_to_hold
        listener = Listener(on_press=self.on_press) if listen else None
        if listener:
            listener.start()
        try:
            self._run_loop(automation or self.main, kwargs or {}, stop_event)
        finally:
            self.execute_script = False
            for key in self.keys_to_hold:
                keyboard.release(key)
            if listener:
                listener.stop()

    def _run_loop(self, automation, kwargs, stop_event):
        while stop_event is None or not stop_event.is_set():
            if self.execute_script:

                # Used to hold a button down during a cycle
                for key in self.keys_to_hold:
                    keyboard.press(key)
                
                original_state = copy.deepcopy(self.__dict__)
                automation(**kwargs)
                if self.has_desynced and self.execute_script:
                    print('Desync detected!')
                    for k, v in original_state.items():
                        if k not in self.keys_not_reset_after_desync and k != "execute_script":
                            self.__dict__[k] = copy.deepcopy(v)
                    self.has_desynced = False
                    self.has_previously_desynced = True
                    self.key_press(self.reload_key, wait=1.5)
                else:
                    self.has_previously_desynced = False
                    self.count += 1
                    if self.count%5 == 0 and getattr(self, "report_cycles", True):
                        print(f'Number of cycles: {self.count}')
            elif self.count>0:
                for key in self.keys_to_hold:
                    keyboard.release(key)
                if self.print_game_state_at_end:
                    self.print_game_state()
                self.count = 0
            else:
                time.sleep(0.02)

    # ================   AUTOMATION OF INPUTS   ==================

    def key_press(self, keys, hold=0.05, wait=0.08):
        keys = (keys,) if not isinstance(keys, (tuple, list)) else tuple(keys)
        for key in keys:
            keyboard.press(key)
        time.sleep(hold)
        for key in keys:
            keyboard.release(key)
        time.sleep(wait)

    def execute_inputs(self, inputs):
        for input in inputs:
            if not self.execute_script:
                print('Execution aborted!')
                return
            if isinstance(input, tuple):
                self.key_press(*input)
            else:
                self.key_press(input)
    
    # ================   ANTI-DESYNC FUNCTIONALITY   ==================

    def get_window_geometry(self, window):
        geom = window.get_geometry()
        root = window.query_tree().root
        coords = window.translate_coords(root, 0, 0)

        return (-coords.x, -coords.y, geom.width, geom.height)

    def take_screenshot(self, get_screen_region):
        window = [win for win in ewmh.getClientList() if self.win_name_filter in win.get_wm_name()]
        if window:
            window = window[0]
        else:
            print('No matching window found')
            return None, None

        geom = self.get_window_geometry(window)
        screen_region = get_screen_region(geom)

        return pyautogui.screenshot(region=screen_region).convert('RGB')

    def images_match(self, screenshot, ref_img, threshold=1000):
        width, height = ref_img.size
        screenshot = screenshot.resize((width, height), Image.Resampling.LANCZOS)

        total_diff = 0
        for x in range(width):
            for y in range(height):
                rgb_val1 = screenshot.getpixel((x, y))
                rgb_val2 = ref_img.getpixel((x, y))
                for colour in range(3):
                    total_diff += abs(rgb_val1[colour] - rgb_val2[colour])

        return total_diff < threshold
