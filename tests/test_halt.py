"""«Джарвис, стоп»: команда обрывается сразу, следующий шаг не начинается. Мышь, сеть и микрофон не трогаем."""
import subprocess
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import halt
import scenes


def during(action, after=.15):
    """Выполнить action как команду и сказать «стоп» через after секунд. Вернуть (остановлено ли, сколько заняло)."""
    box = {}

    def work():
        started = time.monotonic()
        try:
            with halt.command():
                action()
            box["stopped"] = False
        except halt.Stopped:
            box["stopped"] = True
        box["took"] = time.monotonic() - started

    thread = threading.Thread(target=work)
    thread.start()
    time.sleep(after)
    halt.stop()
    thread.join(10)
    return box["stopped"], box["took"]


class HaltTests(unittest.TestCase):
    def test_outside_a_command_nothing_changes(self):
        self.assertFalse(halt.busy())
        self.assertFalse(halt.stop())
        halt.check()
        halt.sleep(.01)
        self.assertEqual(halt.wait(lambda x: x + 1, 1), 2)

    def test_pause_and_network_break_at_once(self):
        for action in (lambda: halt.sleep(5), lambda: halt.wait(time.sleep, 5)):
            stopped, took = during(action)
            self.assertTrue(stopped)
            self.assertLess(took, .6)

    def test_errors_and_results_pass_through(self):
        with halt.command():
            self.assertEqual(halt.wait(lambda: "да"), "да")
            with self.assertRaises(KeyError):
                halt.wait({}.__getitem__, 1)
        self.assertFalse(halt.busy())

    def test_stop_is_not_swallowed_by_error_handlers(self):
        done = []

        def steps():
            for n in range(5):
                try:
                    halt.sleep(.2)
                    done.append(n)
                except Exception:  # noqa: BLE001
                    done.append("проглотили")
        stopped, _ = during(steps, .3)
        self.assertTrue(stopped)
        self.assertEqual(done, [0])

    @unittest.skipUnless(sys.platform == "win32", "Windows")
    def test_program_is_closed(self):
        stopped, took = during(lambda: halt.run([sys.executable, "-c", "import time; time.sleep(20)"], timeout=30, text=True), .5)
        self.assertTrue(stopped)
        self.assertLess(took, 3)
        with halt.command():
            result = halt.run([sys.executable, "-c", "print('ok')"], timeout=20, text=True)
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "ok"))
        with self.assertRaises(subprocess.TimeoutExpired):
            halt.run([sys.executable, "-c", "import time; time.sleep(20)"], timeout=.3, text=True)

    def test_scene_stops_between_steps(self):
        ran = []

        def do(step):
            ran.append(step)
            halt.sleep(.2)
            return "Готово."
        scene = {"name": "работа", "steps": ["открой почту", "открой ютуб", "громче"]}
        stopped, _ = during(lambda: scenes.run(scene, do), .1)
        self.assertTrue(stopped)
        self.assertEqual(ran, ["открой почту"])

    def test_phrases(self):
        for text in ("стоп", "Стоп.", "остановись!", "останови всё", "хватит", "stop"):
            self.assertTrue(halt.asked(text), text)
        for text in ("останови музыку", "стоп музыка", "поставь на стоп", "отмена таймера", ""):
            self.assertFalse(halt.asked(text), text)


class BrainTests(unittest.TestCase):
    def brain(self, reply):
        import brain

        with patch.object(brain.Brain, "__init__", lambda self: None):
            made = brain.Brain()
        made.pilot, made.links, made.hub = Mock(), Mock(), Mock()
        made.pilot.running.is_set.return_value = False
        made._reply = reply
        return made

    def test_stop_from_another_channel(self):
        made = self.brain(lambda channel, text, on_sentence: halt.sleep(5))
        box = {}
        thread = threading.Thread(target=lambda: box.update(reply=made.ask("voice", "открой сайт")))
        started = time.monotonic()
        thread.start()
        time.sleep(.15)
        self.assertEqual(made.ask("app", "стоп"), halt.DONE)
        thread.join(5)
        self.assertEqual(box["reply"], halt.DONE)
        self.assertLess(time.monotonic() - started, 1)

    def test_idle_stop_is_an_ordinary_phrase(self):
        self.assertEqual(self.brain(lambda channel, text, on_sentence: "обычный ответ").ask("app", "стоп"), "обычный ответ")


class ListenerTests(unittest.TestCase):
    def listener(self, partials):
        import listener

        made = listener.Listener.__new__(listener.Listener)
        made._wake_words = ["джарвис"]
        made._wake_audio = lambda chunk: chunk
        made._stop_rec = Mock()
        made._stop_rec.AcceptWaveform.return_value = False
        made._stop_rec.PartialResult.side_effect = ['{"partial": "%s"}' % p for p in partials]
        made.on_stop = Mock()
        return made

    def feed(self, partials, single=False):
        made = self.listener(partials)
        with halt.command():
            return [made._stop_feed(b"", single) for _ in partials].count(True)

    def test_name_and_stop(self):
        self.assertEqual(self.feed(["джарвис", "джарвис стоп", "джарвис стоп"]), 1)
        self.assertEqual(self.feed(["стоп", "стоп", "стоп"]), 0)  # в кино
        self.assertEqual(self.feed(["стоп", "стоп"], single=True), 1)  # пилот водит мышью
        self.assertEqual(self.feed(["джарвис стоп", "джарвис поставь", "джарвис поставь музыку"]), 0)
        self.assertEqual(self.feed(["джарвис останови", "джарвис останови", "джарвис останови музыку"]), 0)
        self.assertEqual(self.feed(["джарвис останови"] * 6), 1)

    def test_only_while_busy(self):
        made = self.listener(["джарвис стоп"] * 3)
        self.assertFalse(made._stop_feed(b""))
        made._stop_rec.AcceptWaveform.assert_not_called()

    def test_own_voice_does_not_stop(self):
        made = self.listener(["джарвис стоп"] * 3)
        made.is_muted, made.barge_allowed = (lambda: True), (lambda: False)
        with halt.command():
            self.assertFalse(any(made._stop_feed(b"") for _ in range(3)))


if __name__ == "__main__":
    unittest.main()
