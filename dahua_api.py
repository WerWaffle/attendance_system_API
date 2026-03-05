"""
Модуль dahua_api для взаимодействия с устройствами контроля доступа Dahua.
(Некоторые функции могут не работать для определённой модели из-за отсутсвия
поддержки в самих устройствах; Я писал код для двух моделей: DHI-ASI1201M-MEP
и DHI-ASI1201M-MEW).

Этот модуль предоставляет набор методов для управления и настройки устройств Dahua.
Он включает в себя методы:
    * перезагрузки устройства reboot_device();
    * получения системной информации get_system_info();
    * получения сетевой конфигурации get_basic_config();
    * получения информации о записях прикладывания карт get_control_card_rec();
    * получения системного времени get_system_time();
    * установки системного времени set_system_time().

Все эндпоинты взяты из официального источника DAHUA HTTP API FOR IPC (Version 1.40) 
"""

import re
from typing import Any, Dict
from datetime import datetime
from collections import defaultdict

import requests
from requests.auth import HTTPDigestAuth


key_map = {
    "CreateTime": "create_time",
    "CardNo": "card_no",
    "CardName": "card_name",
}

def convert_logs_to_list(logs):
    """
    Преобразует словарь с логами в список записей.

    Эта функция обрабатывает словарь, содержащий данные логов, идентифицирует записи по
    ключам, начинающимся с "records[", и преобразует соответствующие значения в
    список словарей с более читаемыми ключами. Также обрабатывает поля с временными метками,
    преобразуя их в объекты `datetime`.
    """
    records_list = []
    record_dict = defaultdict(dict)
    previous_key = None

    for key, value in logs.items():
        if key.startswith("records["):
            parts = key.split(".")
            current_key = parts[0]

            if previous_key and previous_key != current_key:
                records_list.append(dict(record_dict))
                record_dict.clear()
            time_keys = ["CreateTime"]
            if parts[-1] in time_keys:
                value = datetime.fromtimestamp(int(value))

            record_dict[key_map.get(parts[-1])] = value
            previous_key = current_key
    if record_dict:
        records_list.append(dict(record_dict))

    return records_list


class DahuaAPI:
    """
    Класс для взаимодействия устройствами контроля доступа Dahua.
    """

    def __init__(self, ip: str, username: str, password: str):
        self.base_url = f"http://{ip}/cgi-bin/"
        self.auth = HTTPDigestAuth(username, password)
        self.session = requests.Session()
        self.session.auth = self.auth

    def parse_response(self, response):
        """
        Парсит ответ от API-запроса к устройству Dahua.

        Этот метод обрабатывает HTTP-ответ от API устройства Dahua. Он декодирует
        содержимое ответа, проверяет код состояния и возвращает структурированный
        результат. Если ответ успешен (код состояния 200), он пытается разобрать
        содержимое как словарь пар ключ-значение. Если ответ содержит ошибку,
        возвращается соответствующее сообщение об ошибке.
        """
        content = response.content.decode("utf-8").strip()
        status_code = response.status_code

        if status_code == 200:
            if "\r\n" not in content and "=" not in content:
                return {"result": content, "status_code": status_code}

            try:
                content_dict = dict(
                    line.split("=", 1) for line in content.split("\r\n") if "=" in line
                )
                content_dict["status_code"] = status_code
                return content_dict
            except Exception:
                return {
                    "result": f"Неверный параметр {content}",
                    "status_code": status_code,
                }

        if status_code == 400:
            return {
                "result": "Ошибка: Неверный запрос. Проверьте параметры.",
                "status_code": status_code,
            }

        return {"result": content, "status_code": status_code}

    def _get(self, endpoint: str, params: Dict[str, Any] = None):
        url = f"{self.base_url}{endpoint}"
        response = self.session.get(url, params=params)
        return self.parse_response(response)

    def _post(self, endpoint: str, data: Dict[str, Any]):
        url = f"{self.base_url}{endpoint}"
        response = self.session.post(url, data=data)
        return self.parse_response(response)
    
    def reboot_device(self):
        """Перезагрузить устройство."""
        endpoint = "configManager.cgi?action=reboot"
        return self._post(endpoint, data={})

    def get_system_info(self):
        """Получить системную информацию."""
        endpoint = "magicBox.cgi?action=getSystemInfo"
        return self._get(endpoint)

    def get_basic_config(self):
        """Получить базовую конфигурацию сети."""
        endpoint = "configManager.cgi?action=getConfig&name=Network"
        return self._get(endpoint)

    def get_system_time(self):
        """Получить текущее системное время."""
        endpoint = "global.cgi?action=getCurrentTime"
        return self._get(endpoint)

    def set_system_time(self, date: str, time: str):
        """
        Установить системное время.
        Формат даты: ГГГГ-ММ-ДД
        Формат времени: ЧЧ-ММ-СС
        Объединяет дату и время с %20 между ними.
        Символ %20 используется для добавления пробела.
        """

        date_pattern = r"^\d{4}-\d{2}-\d{2}$"
        if not re.match(date_pattern, date):
            raise ValueError("Неверный формат даты. Ожидается ГГГГ-ММ-ДД.")

        time_pattern = r"^\d{2}:\d{2}:\d{2}$"
        if not re.match(time_pattern, time):
            raise ValueError("Неверный формат времени. Ожидается ЧЧ:ММ:СС.")

        device_datetime = f"{date}%20{time}"
        endpoint = f"global.cgi?action=setCurrentTime&time={device_datetime}"

        return self._get(endpoint)

    def get_control_card_rec(
        self,
        card_no: str = None,
        start_time: datetime = None,
        end_time: datetime = None,
    ):
        """
        Получить автономные записи с устройства.
        start_time и end_time должны быть объектами Python datetime,
        используются для преобразования в Unix timestamp.
        """
        endpoint = "recordFinder.cgi?action=find&name=AccessControlCardRec"

        if start_time:
            if isinstance(start_time, datetime):
                start_time = int(start_time.timestamp())
            else:
                raise ValueError("start_time должен быть объектом Python datetime")

        if end_time:
            if isinstance(end_time, datetime):
                end_time = int(end_time.timestamp())
            else:
                raise ValueError("end_time должен быть объектом Python datetime")

        if card_no:
            endpoint += f"&condition.CardNo={card_no}"
        if start_time:
            endpoint += f"&StartTime={start_time}"
        if end_time:
            endpoint += f"&EndTime={end_time}"

        card_records = self._get(endpoint)

        records = convert_logs_to_list(card_records)
        logs = {
            "records": records,
            "found": card_records.get("found"),
            "status_code": card_records.get("status_code"),
        }

        return logs

