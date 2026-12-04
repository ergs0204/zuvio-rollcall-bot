import unittest
from unittest.mock import MagicMock, patch

from urllib3.exceptions import ReadTimeoutError

from Zuvio import ZuvioBot


class BrowserRecoveryTests(unittest.TestCase):
    def make_bot(self):
        bot = ZuvioBot()
        bot.is_active_time = MagicMock(return_value=True)
        bot.sleep_interruptible = MagicMock(return_value=False)
        bot.notify = MagicMock()
        return bot

    def test_ai_transport_timeout_reaches_session_supervisor(self):
        bot = self.make_bot()
        bot.driver = MagicMock()
        bot.driver.page_source = 'No active rollcall'
        bot.suggest_unanswered_question = MagicMock(
            side_effect=ReadTimeoutError(None, '/', 'timed out')
        )
        with self.assertRaises(ReadTimeoutError):
            bot.run_session({'course': 'Course'})

    @patch('Zuvio.log')
    def test_timeout_restarts_browser_logs_in_and_resumes_scanning(self, log):
        bot = self.make_bot()
        bot.start_driver = MagicMock()
        bot.stop_driver = MagicMock()
        bot.login = MagicMock()
        bot.get_courses = MagicMock(return_value={'course': 'Course'})
        bot.load_config = MagicMock(return_value={'user': 'test', 'pass': 'test'})
        bot.notify_startup = MagicMock()
        bot.sleep_until_next_window = MagicMock()

        def session(courses):
            if bot.run_session.call_count == 1:
                raise ReadTimeoutError(None, '/', 'timed out')
            bot.stop_event.set()

        bot.run_session = MagicMock(side_effect=session)
        bot.run_monitoring_loop()

        self.assertEqual(bot.start_driver.call_count, 2)
        self.assertEqual(bot.login.call_count, 2)
        self.assertEqual(bot.run_session.call_count, 2)
        self.assertEqual(bot.stop_driver.call_count, 2)
        bot.sleep_until_next_window.assert_not_called()
        bot.sleep_interruptible.assert_called_once_with(30)

    @patch('Zuvio.log')
    def test_failed_startup_retries_without_waiting_until_tomorrow(self, log):
        bot = self.make_bot()
        bot.load_config = MagicMock(return_value={'user': 'test', 'pass': 'test'})
        bot.start_driver = MagicMock(side_effect=RuntimeError('browser unavailable'))
        bot.stop_driver = MagicMock()
        bot.sleep_until_next_window = MagicMock()
        bot.sleep_interruptible.side_effect = lambda _: bot.stop_event.set() or True

        bot.run_monitoring_loop()

        bot.stop_driver.assert_called_once()
        bot.sleep_until_next_window.assert_not_called()
        bot.sleep_interruptible.assert_called_once_with(30)


if __name__ == '__main__':
    unittest.main()
