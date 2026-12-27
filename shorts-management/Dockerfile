FROM python:3.12-slim

WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y \
    gcc \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Built from the repository root, because the scripts import shared/
# Copy requirements and install Python dependencies
COPY shorts-management/web_requirements.txt requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY shared/ /app/shared/
COPY shorts-management/ /app/shorts-management/
WORKDIR /app/shorts-management

# Set environment variables
ENV FLASK_ENV=production
ENV PYTHONPATH=/app
# The published port decides who can reach the page
ENV WEB_UI_HOST=0.0.0.0

# Expose port
EXPOSE 5000

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD curl -f http://localhost:5000/ || exit 1

# Run the application
CMD ["python", "web_ui.py"]
