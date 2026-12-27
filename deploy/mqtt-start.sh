#!/bin/sh
set -eu
umask 077
file=/run/broker/passwords
printf 'reader:%s\ngateway:%s\n' "$(cat /run/secrets/mqtt_reader_password)" "$(cat /run/secrets/mqtt_writer_password)" > "$file"
mosquitto_passwd -U "$file"
chown mosquitto:mosquitto "$file"
chmod 0600 "$file"
exec mosquitto -c /opt/relay/mosquitto.conf
