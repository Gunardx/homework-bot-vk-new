import logging
import os
import random
import sys
import time
from http import HTTPStatus

import requests
import vk_api
from dotenv import load_dotenv


load_dotenv()

PRACTICUM_TOKEN = os.getenv('PRACTICUM_TOKEN')
VK_TOKEN = os.getenv('VK_TOKEN')
VK_USER_ID = os.getenv('VK_USER_ID')

RETRY_PERIOD = 600
ENDPOINT = 'https://practicum.yandex.ru/api/user_api/homework_statuses/'
HEADERS = {'Authorization': f'OAuth {PRACTICUM_TOKEN}'}

HOMEWORK_VERDICTS = {
    'approved': 'Работа проверена: ревьюеру всё понравилось. Ура!',
    'reviewing': 'Работа взята на проверку ревьюером.',
    'rejected': 'Работа проверена: у ревьюера есть замечания.'
}

logger = logging.getLogger(__name__)


def check_tokens():
    """
    Проверка получения всех необходимых для запуска токенов и id.

    Проверяет доступность переменных окружения,
    которые необходимы для работы программы.
    Если отсутствует хотя бы одна переменная окружения —
    продолжать работу бота нет смысла.
    """
    tokens = {
        'PRACTICUM_TOKEN': PRACTICUM_TOKEN,
        'VK_TOKEN': VK_TOKEN,
        'VK_USER_ID': VK_USER_ID
    }
    error_message = 'Отсутствуют обязательные переменные окружения'
    missing_tokens = [token for token, value in tokens.items() if not value]
    if missing_tokens:
        missing = ', '.join(missing_tokens)
        logger.critical(f'{error_message} {missing}')
        raise EnvironmentError(f'{error_message} {missing}')
    return True


def send_message(vk, message):
    """
    Отвечает за отправку сообщения в VK.

    Отправляет сообщение в VK-чат,
    определяемый переменной окружения VK_USER_ID.
    Она принимает на вход два параметра:
    экземпляр класса vk и строку с текстом сообщения.
    """
    try:
        vk.messages.send(
            user_id=VK_USER_ID,
            message=message,
            random_id=random.randint(0, 100000)
        )
        logger.debug(f'Бот отправил сообщение {message}')
        return True
    except (vk_api.VkApiError, requests.RequestException) as error:
        logger.error(f'Сбой при отправке сообщения в VK: {error}')
        return False


def get_api_answer(timestamp):
    """
    Отвечает за получение данных от API.

    Делает запрос к единственному эндпоинту API-сервиса.
    В качестве параметра в функцию передаётся временна́я метка.
    В случае успешного запроса функция должна вернуть ответ API,
    приведя его из формата JSON к типам данных Python.
    """
    payload = {'from_date': timestamp}
    try:
        response = requests.get(ENDPOINT, headers=HEADERS, params=payload)
    except requests.RequestException as error:
        raise ConnectionError(
            f'Ошибка при запросе к {ENDPOINT} '
            f'с параметрами (headers={HEADERS} и '
            f'params={payload}): {error}'
        ) from error
    if response.status_code != HTTPStatus.OK:
        raise RuntimeError(
            f'Ожидался статус 200, получен {response.status_code}'
        )
    return response.json()


def check_response(response):
    """
    Проверка соответствия полученного ответа ожидаемой структуре.

    Проверяет ответ API на соответствие документации из урока
    «API сервиса Практикум Домашка».
    В качестве параметра функция получает ответ API,
    приведённый к типам данных Python.
    """
    if not isinstance(response, dict):
        raise TypeError(
            'В ответе API ожидается словарь, '
            f'получен {type(response)}'
        )
    if 'homeworks' not in response:
        raise KeyError('Отсутствует ключ homeworks')
    if 'current_date' not in response:
        raise KeyError('Отсутствует ключ current_date')
    if not isinstance(response['homeworks'], list):
        raise TypeError(
            'В ответе API под ключом "homeworks" ожидается '
            f'список, получен {type(response["homeworks"])}'
        )
    return response['homeworks']


def parse_status(homework):
    """
    Обработка статуса домашки и подготовка сообщения.

    Извлекает из информации о конкретной домашней работе статус этой работы.
    В качестве параметра функция получает только один элемент
    из списка домашних работ.
    В случае успеха функция возвращает подготовленную для отправки в VK строку,
    содержащую один из вердиктов словаря HOMEWORK_VERDICTS.
    """
    if not isinstance(homework, dict):
        raise TypeError(
            'В ответе API ожидается словарь homework, '
            f'получен {type(homework)}'
        )
    if 'status' not in homework:
        raise KeyError('В словаре homework отсутствует ключ status')
    if 'homework_name' not in homework:
        raise KeyError('В словаре homework отсутствует ключ homework_name')
    status = homework['status']
    homework_name = homework['homework_name']
    if status not in HOMEWORK_VERDICTS:
        raise ValueError('Неизвестный статус домашней работы')
    verdict = HOMEWORK_VERDICTS[status]
    return f'Изменился статус проверки работы "{homework_name}". {verdict}'


def main():
    """Основная логика работы бота.

    Сделать запрос к API, проверить ответ.
    Если есть обновления —
    получить статус работы из обновления и отправить сообщение в VK.
    Подождать 10 минут и по новой.
    """
    # Проверка токенов
    check_tokens()
    # Создание сессии
    vk_session = vk_api.VkApi(token=VK_TOKEN)
    vk = vk_session.get_api()
    timestamp = int(time.time())
    # Переменная для сохранения сообщения последней проверки
    last_message = None

    while True:
        try:
            response = get_api_answer(timestamp=timestamp)
            homeworks = check_response(response=response)
            timestamp = response.get('current_date', timestamp)
            if homeworks:
                message = parse_status(homework=homeworks[0])
                if message and message != last_message:
                    if send_message(vk, message):
                        last_message = message
            else:
                logger.debug('В ответе отсутствуют новые статусы')
        except Exception as error:
            message = f'Сбой в работе программы: {error}'
            logger.error(message)
            if message != last_message:
                if send_message(vk, message):
                    last_message = message
        finally:
            time.sleep(RETRY_PERIOD)


if __name__ == '__main__':
    logger.setLevel(logging.DEBUG)
    handler = logging.StreamHandler(sys.stdout)
    formatter = logging.Formatter('%(asctime)s, %(levelname)s, %(message)s')
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    main()
