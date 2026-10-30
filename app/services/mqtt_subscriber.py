import json
import logging
import os

import paho.mqtt.client as mqtt
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.repositories.telemetry import (
    ingest_telemetry_event,
    parse_utc_timestamp,
)
from app.schemas.payloads import TelemetryEventSchema


logger = logging.getLogger("uvicorn.error")

TELEMETRY_TOPIC_FILTER = "oujai/v1/beds/+/+/telemetry"
HEARTBEAT_TOPIC = "oujai/v1/sim/status"


def process_mqtt_message(
    topic: str,
    payload: bytes,
    session_factory=SessionLocal,
) -> dict:
    if topic == HEARTBEAT_TOPIC:
        try:
            heartbeat = json.loads(payload.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("Invalid heartbeat JSON payload.") from exc

        if not isinstance(heartbeat, dict):
            raise ValueError("Heartbeat payload must be a JSON object.")

        if heartbeat.get("schema_version") != "1.0":
            raise ValueError("Unsupported heartbeat schema version.")

        parse_utc_timestamp(heartbeat.get("timestamp_utc", ""))

        active_beds = heartbeat.get("active_beds")
        if type(active_beds) is not int or not 0 <= active_beds <= 30:
            raise ValueError("Heartbeat active_beds must be between 0 and 30.")

        speed = heartbeat.get("simulation_speed_multiplier")
        if (
            isinstance(speed, bool)
            or not isinstance(speed, (int, float))
            or speed < 0
        ):
            raise ValueError("Invalid simulation_speed_multiplier.")

        seed = heartbeat.get("seed")
        if type(seed) is not int:
            raise ValueError("Heartbeat seed must be an integer.")

        logger.info(
            "Simulator heartbeat received: active_beds=%s seed=%s",
            active_beds,
            seed,
        )

        return {
            "message_type": "heartbeat",
            "active_beds": active_beds,
            "seed": seed,
        }

    parts = topic.split("/")

    if (
        len(parts) != 6
        or parts[0] != "oujai"
        or parts[1] != "v1"
        or parts[2] != "beds"
        or parts[5] != "telemetry"
    ):
        raise ValueError(f"Unsupported MQTT topic: {topic}")

    try:
        payload_data = json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid telemetry JSON payload.") from exc

    if not isinstance(payload_data, dict):
        raise ValueError("Telemetry payload must be a JSON object.")

    event = TelemetryEventSchema.model_validate(payload_data)

    topic_department = parts[3]
    topic_bed_id = parts[4]

    if event.department.value != topic_department:
        raise ValueError("MQTT topic department does not match payload.")

    if event.bed_id != topic_bed_id:
        raise ValueError("MQTT topic bed_id does not match payload.")

    with session_factory() as db:
        result = ingest_telemetry_event(db, event)

    return {
        "message_type": "telemetry",
        **result,
    }


class MQTTTelemetrySubscriber:

    def __init__(self):
        self.broker_host = os.getenv("MQTT_BROKER_HOST", "localhost")
        self.broker_port = int(os.getenv("MQTT_BROKER_PORT", "1883"))
        self.client_id = os.getenv(
            "MQTT_CLIENT_ID",
            "oujai-backend-subscriber",
        )
        self.client = None

    def start(self):
        if self.client is not None:
            return

        if not 1 <= self.broker_port <= 65535:
            raise ValueError("MQTT_BROKER_PORT must be between 1 and 65535.")

        client = mqtt.Client(
            callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
            client_id=self.client_id,
        )

        username = os.getenv("MQTT_USERNAME")
        password = os.getenv("MQTT_PASSWORD")

        if username:
            client.username_pw_set(username, password)

        client.on_connect = self._on_connect
        client.on_message = self._on_message

        self.client = client

        client.connect_async(
            self.broker_host,
            self.broker_port,
            keepalive=60,
        )

        client.loop_start()

        logger.info(
            "MQTT subscriber started for broker %s:%s",
            self.broker_host,
            self.broker_port,
        )

    def _on_connect(
        self,
        client,
        userdata,
        flags,
        reason_code,
        properties,
    ):
        if reason_code.is_failure:
            logger.error(
                "MQTT connection failed: %s",
                reason_code,
            )
            return

        logger.info("Connected to MQTT broker.")

        client.subscribe(TELEMETRY_TOPIC_FILTER, qos=1)
        client.subscribe(HEARTBEAT_TOPIC, qos=1)

        logger.info(
            "Subscribed to %s and %s",
            TELEMETRY_TOPIC_FILTER,
            HEARTBEAT_TOPIC,
        )

    def _on_message(self, client, userdata, message):
        try:
            result = process_mqtt_message(
                topic=message.topic,
                payload=message.payload,
            )

            logger.info(
                "MQTT message processed: type=%s bed=%s",
                result.get("message_type"),
                result.get("bed_id", "N/A"),
            )

        except Exception:
            logger.exception(
                "Failed to process MQTT message from topic %s",
                message.topic,
            )

    def stop(self):
        if self.client is None:
            return

        self.client.disconnect()
        self.client.loop_stop()
        self.client = None

        logger.info("MQTT subscriber stopped.")
