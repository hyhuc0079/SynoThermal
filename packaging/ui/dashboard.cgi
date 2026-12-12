#!/bin/sh
# DSM handles the session. Never forward client headers, cookies or URLs to the collector.
PATH=/usr/bin:/bin:/usr/syno/bin
export PATH
deny() {
    printf 'Status: %s\r\nContent-Type: application/json\r\nCache-Control: no-store\r\n\r\n{}' "$1"
    exit 0
}
[ "$REQUEST_METHOD" = GET ] || deny "405 Method Not Allowed"
user=$(/usr/syno/synoman/webman/modules/authenticate.cgi) || deny "403 Forbidden"
case "$user" in ""|-*) deny "403 Forbidden";; esac
groups=$(id -Gn "$user") || deny "403 Forbidden"
case " $groups " in *" administrators "*) ;; *) deny "403 Forbidden";; esac
printf 'Content-Type: application/json\r\nCache-Control: no-store\r\nX-Content-Type-Options: nosniff\r\n\r\n'
exec curl -q -fsS --noproxy '*' --max-time 4 http://127.0.0.1:8765/api/v1/dashboard
