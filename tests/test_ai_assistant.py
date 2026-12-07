import json
import unittest
from unittest.mock import patch
from selenium.common.exceptions import TimeoutException

from Zuvio import ZuvioBot, build_ai_messages, request_ai_suggestion


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def read(self):
        return json.dumps(self.payload).encode('utf-8')


class FakeElement:
    def __init__(self, text='', element_id='', unanswered=False, has_image=False,
                 answer_state='', text_content=None, is_title=False):
        self.text = text
        self.text_content = text if text_content is None else text_content
        self.element_id = element_id
        self.unanswered = unanswered
        self.has_image = has_image
        self.answer_state = answer_state
        self.is_title = is_title
        self.screenshot_as_base64 = 'question-image'

    def find_elements(self, by, value):
        if value == 'i-c-l-q-q-b-b-mini-box-gray':
            return [object()] if self.unanswered else []
        if value == 'i-c-l-q-q-b-title':
            return [FakeElement(
                '',
                self.element_id,
                text_content=self.text,
                is_title=True
            )]
        if value == "img, canvas, [style*='background-image']":
            return [object()] if self.has_image else []
        return []

    def get_attribute(self, name):
        if name == 'data-id' and self.is_title:
            return self.element_id
        if name == 'textContent':
            return self.text_content
        if name == 'onclick' and self.answer_state:
            return f"GAFA_clickQuestion('{self.element_id}','essay','{self.answer_state}')"
        return ''

    def is_displayed(self):
        return True


class FakeDriver:
    def __init__(self, cards, detail, legacy_detail=None):
        self.cards = cards
        self.detail = detail
        self.legacy_detail = legacy_detail or detail
        self.clicked = []

    def get(self, url):
        self.url = url

    def find_elements(self, by, value):
        if value == 'i-c-l-q-question-box':
            return self.cards
        if value == '.i-a-c-question-template':
            return [self.detail]
        if value == ".i-answer-content, [class*='i-a-c-q-t-q-b']":
            return [self.legacy_detail]
        return []

    def execute_script(self, script, element):
        self.clicked.append(element)


class FakeWait:
    def __init__(self, driver, timeout):
        self.driver = driver

    def until(self, condition):
        result = condition(self.driver)
        if not result:
            raise TimeoutException()
        return result


class AiAssistantTests(unittest.TestCase):
    @patch('Zuvio.WebDriverWait', FakeWait)
    def test_extractor_matches_title_with_different_whitespace(self):
        card = FakeElement('期末回饋填寫請提供紀錄', 'feedback', unanswered=True)
        detail = FakeElement('未作答\n期末回饋填寫\n請提供紀錄\n上傳圖片')
        bot = ZuvioBot()
        bot.driver = FakeDriver([card], detail)

        self.assertEqual(
            bot.get_unanswered_question('course-1'),
            ('course-1:feedback', detail.text, None)
        )

    @patch('Zuvio.WebDriverWait', FakeWait)
    @patch('Zuvio.log')
    def test_unreadable_question_does_not_block_next_scan(self, log):
        broken = FakeElement('Broken question', 'broken', unanswered=True)
        active = FakeElement('Next question', 'next', unanswered=True)
        bot = ZuvioBot()
        bot.driver = FakeDriver([broken, active], FakeElement('Next question\nChoices'))

        self.assertIsNone(bot.get_unanswered_question('course-1'))
        self.assertEqual(
            bot.get_unanswered_question('course-1'),
            ('course-1:next', 'Next question\nChoices', None)
        )
        self.assertNotIn('course-1:broken', bot.ai_seen_questions)
        self.assertIn('course-1:broken', bot.ai_question_retry_after)

    def test_build_messages_attaches_question_image(self):
        messages = build_ai_messages('Question and choices', 'image-data')

        user_content = messages[1]['content']
        self.assertEqual(user_content[0]['type'], 'text')
        self.assertIn('Question and choices', user_content[0]['text'])
        self.assertEqual(
            user_content[1]['image_url']['url'],
            'data:image/png;base64,image-data'
        )

    @patch('Zuvio.urllib.request.urlopen')
    def test_request_uses_bearer_token_and_returns_text(self, urlopen):
        urlopen.return_value = FakeResponse({
            'choices': [{'message': {'content': ' Suggested answer '}}]
        })

        result = request_ai_suggestion(
            'https://example.com/v1/chat/completions',
            'secret-token',
            'test-model',
            'Question'
        )

        request = urlopen.call_args.args[0]
        payload = json.loads(request.data.decode('utf-8'))
        self.assertEqual(request.get_header('Authorization'), 'Bearer secret-token')
        self.assertEqual(payload['model'], 'test-model')
        self.assertEqual(result, 'Suggested answer')

    @patch('Zuvio.urllib.request.urlopen')
    def test_request_supports_list_response_content(self, urlopen):
        urlopen.return_value = FakeResponse({
            'choices': [{'message': {'content': [
                {'type': 'text', 'text': 'First'},
                {'type': 'text', 'text': 'Second'}
            ]}}]
        })

        result = request_ai_suggestion(
            'https://example.com/v1/chat/completions',
            'secret-token',
            'test-model',
            'Question'
        )

        self.assertEqual(result, 'First\nSecond')

    @patch('Zuvio.urllib.request.urlopen')
    def test_request_rejects_empty_response_content(self, urlopen):
        urlopen.return_value = FakeResponse({
            'choices': [{'message': {'content': '  '}}]
        })

        with self.assertRaisesRegex(ValueError, '未回傳作答建議'):
            request_ai_suggestion(
                'https://example.com/v1/chat/completions',
                'secret-token',
                'test-model',
                'Question'
            )

    @patch('Zuvio.WebDriverWait', FakeWait)
    def test_extractor_skips_seen_question_and_captures_visual_question(self):
        seen = FakeElement('Seen question', 'seen-id', unanswered=True)
        active = FakeElement('Active question', 'active-id', unanswered=True)
        detail = FakeElement(
            'Active question\nA. First\nB. Second',
            has_image=True
        )
        driver = FakeDriver(
            [seen, active],
            detail,
            legacy_detail=FakeElement('Active question')
        )
        bot = ZuvioBot()
        bot.driver = driver
        bot.ai_seen_questions.add('course-1:seen-id')

        question = bot.get_unanswered_question('course-1')

        self.assertEqual(
            question,
            ('course-1:active-id', 'Active question\nA. First\nB. Second', 'question-image')
        )
        self.assertEqual(driver.clicked, [active])

    @patch('Zuvio.WebDriverWait', FakeWait)
    def test_extractor_uses_card_answer_state_when_color_marker_changes(self):
        active = FakeElement(
            'New question',
            'new-id',
            unanswered=False,
            answer_state='NO'
        )
        detail = FakeElement('New question\nWrite your response')
        driver = FakeDriver([active], detail)
        bot = ZuvioBot()
        bot.driver = driver

        question = bot.get_unanswered_question('course-1')

        self.assertEqual(
            question,
            ('course-1:new-id', 'New question\nWrite your response', None)
        )


if __name__ == '__main__':
    unittest.main()
