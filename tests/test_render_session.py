import io
import json
import unittest

from rich.console import Console
from vigil.render_session import event_frame, serve


class FakeLive:
    instances = []

    def __init__(self, frame, **kwargs):
        self.frames = [frame]
        self.stopped = False
        self.instances.append(self)

    def start(self, refresh=False):
        pass

    def update(self, frame, refresh=False):
        self.frames.append(frame)

    def stop(self):
        self.stopped = True


class RenderSessionTest(unittest.TestCase):
    def setUp(self):
        FakeLive.instances.clear()

    def test_one_live_for_multiple_modules(self):
        events = [
            {"version": 1, "type": "triage", "step": "6/7", "title": "Mount",
             "language": "en", "lines": ["│ Target · /dev/sdb1"]},
            {"version": 1, "type": "activity", "title": "ClamAV", "percent": 35,
             "metrics": [["Results received", "35/100"]]},
            {"version": 1, "type": "result", "title": "Result", "rows": [["Status", "Complete"]]},
        ]
        serve(io.StringIO("".join(json.dumps(e) + "\n" for e in events)),
              Console(file=io.StringIO()), live_factory=FakeLive)
        self.assertEqual(len(FakeLive.instances), 1)
        self.assertEqual(len(FakeLive.instances[0].frames), 3)
        self.assertTrue(FakeLive.instances[0].stopped)

    def test_release_and_invalid_event(self):
        source = io.StringIO(
            '{"version":1,"type":"activity","title":"A"}\n'
            '{"version":1,"type":"release"}\n'
            '{"version":1,"type":"activity","percent":900}\n'
            '{"version":1,"type":"result","title":"B"}\n')
        output = io.StringIO()
        serve(source, Console(file=output), live_factory=FakeLive)
        self.assertEqual(len(FakeLive.instances), 2)
        self.assertTrue(all(instance.stopped for instance in FakeLive.instances))
        self.assertIn("invalid progress", output.getvalue())

    def test_literal_values(self):
        frame = event_frame({"version": 1, "type": "result", "title": "Result",
                             "rows": [["Target", "[bold]name[/bold]"]]})
        output = io.StringIO()
        Console(file=output, width=80).print(frame)
        self.assertIn("[bold]name[/bold]", output.getvalue())


if __name__ == "__main__":
    unittest.main()
