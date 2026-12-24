---
skill: rest_api
title: "REST API design principles"
tier: 1
---
A REST API models the domain as resources identified by URLs and uses HTTP methods to act on them. GET should be safe, meaning that it does not change state. PUT and DELETE are idempotent, so repeating the same request has the same effect as sending it once, whereas POST is generally not. Status codes tell the client what happened: 2xx for success, 4xx for client errors and 5xx for server errors. Requests should be stateless, so each one carries everything the server needs to process it. Consistent error bodies make failures easier to handle in client code.
