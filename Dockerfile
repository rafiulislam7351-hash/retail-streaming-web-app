# Use an official lightweight Python runtime as the base image
FROM python:3.11-slim

# Prevent Python from writing .pyc files and enable unbuffered stdout/stderr logging
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

# Set the working directory inside the container
WORKDIR /app

# Copy and install Python dependencies from the root folder
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && \
    pip install --no-cache-dir gunicorn

# Copy the application files from src/ into /app
COPY src/Connection_API.py src/Data.py src/generator.py ./

# Expose the API port
EXPOSE 8000

# Run the Flask API using Gunicorn
CMD ["gunicorn", "-w", "2", "-b", "0.0.0.0:8000", "Connection_API:app"]