# Security
Implemented: bcrypt hashing, JWT (HS256, expiry), server-side project authorization (404 for foreign projects),
magic-byte upload validation + size limit, server-generated storage keys with traversal guard, no public storage
paths, sanitized filenames, generic 500 responses (no stack traces), prod refuses default secret, CORS allow-list.
Not implemented: rate limiting, token revocation, email verification, upload sandboxing of workers
(OpenCV/PyMuPDF parse untrusted files in-process), signed URLs, virus scanning, security audit (v1.12).
