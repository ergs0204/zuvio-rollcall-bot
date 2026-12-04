import unittest
from unittest.mock import MagicMock, patch

from Zuvio import BLOCKED_BROWSER_URLS, ZuvioBot, build_driver


class BrowserResourceTests(unittest.TestCase):
    @patch('Zuvio.webdriver.Chrome')
    def test_driver_uses_lightweight_options_and_blocks_ads(self, chrome):
        driver = MagicMock()
        chrome.return_value = driver

        self.assertIs(build_driver(), driver)

        options = chrome.call_args.kwargs['options']
        self.assertIn('--window-size=1024,768', options.arguments)
        self.assertIn('--disable-extensions', options.arguments)
        self.assertIn('--disable-component-update', options.arguments)
        driver.execute_cdp_cmd.assert_any_call('Network.enable', {})
        driver.execute_cdp_cmd.assert_any_call(
            'Network.setBlockedURLs',
            {'urls': BLOCKED_BROWSER_URLS}
        )

    @patch('Zuvio.WebDriverWait')
    @patch('Zuvio.build_driver')
    def test_start_driver_closes_existing_driver_first(self, build_driver, wait):
        events = []
        old_driver = MagicMock()
        old_driver.quit.side_effect = lambda: events.append('quit')
        new_driver = MagicMock()
        build_driver.side_effect = lambda *_: events.append('build') or new_driver

        bot = ZuvioBot()
        bot.driver = old_driver
        bot.load_config = MagicMock(return_value={})
        bot.start_driver()

        self.assertEqual(events, ['quit', 'build'])
        self.assertIs(bot.driver, new_driver)
        wait.assert_called_once_with(new_driver, 20)


if __name__ == '__main__':
    unittest.main()
