# Dhaba Express Online

A full-stack FastAPI application built to automate restaurant operations, featuring secure user authentication, kitchen management, live status updates via Server-Sent Events (SSE), and real-time weather-based delivery estimation.

## Features
- **User Authentication**: JWT-based registration and login system with role-based access control (Staff vs. Customer).
- **Kitchen Management**: Real-time order processing, payment simulation, and queue management with concurrency control.
- **Live Updates**: Order status tracking in real-time via Server-Sent Events (SSE).
- **Sales Reporting**: Detailed analytics for staff including revenue, status distribution, and best-seller tracking.
- **Robust API**: Built with FastAPI, SQLModel, and Pydantic for high-performance and validated data exchange.

## How to Run

1.  **Install dependencies**:
    ```bash
    uv sync
    ```
2.  **Configure**:
    Copy `.env.example` to `.env` and fill in the required `SECRET_KEY` and `STAFF_PASSWORD`.
3.  **Run**:
    ```bash
    uv run fastapi dev
    ```
4.  **Access**:
    - **API Docs**: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)
    - **Web Interface**: [http://127.0.0.1:8000](http://127.0.0.1:8000)

## Documentation

Full project specification (architecture, API contract, order lifecycle, config, testing, deployment, branching): [SPECS.md](SPECS.md)

## Testing
The project includes a comprehensive suite of 67 integration tests:
```bash
uv run pytest
```

## Submission
- **Live Demo**: [https://dhaba-online-starter.vercel.app](https://dhaba-online-starter.vercel.app)
- **Walkthrough**: Refer to the attached video/screenshots demonstrating the customer ordering flow and staff kitchen management.

