# Real GitHub OAuth Verification

Date: 26 December 2026

Provider: GitHub OAuth
Environment: Local Integration Aggregator and Kubernetes OpenBao
OAuth scope: read:user

## Observed callback response

    {"status":"connected","provider":"github","user":"rithwik"}

## Recorded terminal output

    Token request HTTP status: 202
    Request ID: [REDACTED]
    Poll HTTP status: 200
    Request status: completed
    Access token received: True
    TEST PASSED

The above excerpts are from the successful manual GitHub
OAuth verification. Authorization codes, state values,
API keys, request identifiers and access tokens have
been omitted or redacted.
