#!/bin/bash

fill_next_attestation() {
    local input="$1"
    local output="$2"
    local secret="$3"

    awk -v secret="$secret" '
        {
            replaced = gsub(/REPLACE_WITH_SECRET/, secret)
            total += replaced
            print
        }
        END {
            if (total != 1) {
                exit 1
            }
        }
    ' "$input" > "$output"
}

make_next_basic_auth_snippet() {
    local input="$1"
    local output="$2"

    awk '
        $0 == "    AuthType shibboleth" {
            auth_type += 1
            print "    AuthType Basic"
            print "    AuthName \"MARCEDIT next test\""
            print "    AuthUserFile /tmp/cataloger.htpasswd"
            next
        }
        $0 == "    ShibRequestSetting requireSession 1" {
            shib_setting += 1
            next
        }
        $0 == "    Require shib-session" {
            shib_require += 1
            print "    Require valid-user"
            next
        }
        { print }
        END {
            if (auth_type != 1 || shib_setting != 1 || shib_require != 1) {
                exit 1
            }
        }
    ' "$input" > "$output"
}
