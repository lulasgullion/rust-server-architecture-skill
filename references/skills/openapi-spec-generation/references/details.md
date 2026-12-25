# Offline templates

Adapted from the MIT-licensed OpenAPI Spec Generation examples at the revision
in assistants.json. This local edition uses a transport-only example.

### Template 1: Complete API Specification

Use the reviewed method and path, operationId, parameter locations and media
types. Reference reusable components. Keep required and nullable distinct.
Model security alternatives explicitly, including anonymous access. Include
concrete success and error examples. Bind each status, response header and
body to a documented outcome. Never put live credentials in examples.

```yaml
openapi: 3.1.0
info: {title: Probe, version: 1.0.0}
paths:
  /probe:
    get:
      operationId: probe
      security: [{access: []}]
      parameters:
        - {in: query, name: depth, schema: {type: integer, minimum: 1}, example: 1}
      responses:
        '200':
          description: Ready
          headers:
            X-Revision: {schema: {type: string}, example: v1}
          content:
            application/json:
              schema: {$ref: '#/components/schemas/Ready'}
              example: {ready: true}
        '401':
          description: Missing credentials
          content:
            application/json:
              schema: {type: string}
              example: denied
components:
  securitySchemes:
    access: {type: http, scheme: bearer}
  schemas:
    Ready:
      type: object
      required: [ready]
      properties:
        ready: {type: boolean}
```

Parse JSON and YAML separately and compare both to the reviewed model. Check
the effective routing table and do not invent HTTP paths for other protocols.
