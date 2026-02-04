-- Temporarily point the database trigger to your local machine for testing
-- Replace YOUR_LOCAL_IP with your actual local IP address (not localhost)
-- You can find it with: ifconfig | grep "inet " | grep -v 127.0.0.1

-- Set the backend URL to your local machine
ALTER DATABASE postgres SET app.backend_url = 'http://YOUR_LOCAL_IP:8001';

-- Or use ngrok if you have it:
-- ALTER DATABASE postgres SET app.backend_url = 'https://your-ngrok-url.ngrok.io';

-- Verify the setting
SELECT current_setting('app.backend_url', true);

-- To reset back to production:
-- ALTER DATABASE postgres SET app.backend_url = 'https://convo-backend.fly.dev';