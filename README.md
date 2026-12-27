# OptiChain
## Enterprise Supply Chain Management System with AI-Powered Logistics Optimization

OptiChain is a web-based supply chain management application developed as part of an MBA in Artificial Intelligence and Machine Learning project. It brings key supply chain activities into one platform and provides data-based support for delivery estimation, demand analysis and route mapping.

## Live Demo

Explore the deployed OptiChain application:

**[Open OptiChain Public Demo](https://fog-chilly-cat.abasthan.app)**

The public demo provides read-only access to the supply chain modules and allows visitors to explore the AI-powered features.

### Features

- **Dashboard:** Overview of supply chain activities and records.
- **Supplier Management:** Maintain supplier information and reliability records.
- **Procurement Management:** Manage purchase orders and procurement details.
- **Inventory Management:** Track product quantities, reorder levels and low-stock alerts.
- **Shipment Management:** Maintain shipment and delivery information.
- **Historical Records:** Explore historical supply chain data with filters.
- **AI Delivery Intelligence:** Estimate delivery duration using a trained Random Forest model.
- **AI Demand & Inventory:** Analyse historical monthly demand and identify inventory items at or below their reorder levels.
- **Route Mapping:** Display driving routes, estimated distances and travel durations using external mapping services.
- **Role-Based Access:** Provide access according to Administrator, Procurement Manager, Logistics Manager and Management roles.

### Technologies Used

- Python
- Flask
- MySQL
- HTML, CSS, Bootstrap and JavaScript
- Pandas and NumPy
- Scikit-learn
- Chart.js and Leaflet
- Nominatim and OSRM

### Machine Learning

The delivery prediction module uses a Random Forest model trained on the DataCo Supply Chain Dataset. It estimates shipping duration from selected order and shipping details.

The demand analysis module uses historical monthly category demand and a previous-month baseline. It is not a separately trained demand forecasting model.

### Local Setup

1. Clone or download this repository.
2. Create and activate a Python virtual environment.
3. Install the required packages:

   ```bash
   pip install -r requirements.txt
   ```

4. Create a `.env` file using `.env.example` as a reference.
5. Configure the MySQL database and required environment variables.
6. Import the database structure using the supplied SQL file.
7. Ensure the delivery prediction model is available at the path configured in the application.
8. Start the application:

   ```bash
   python app.py
   ```

9. Open `http://127.0.0.1:5000` in your browser.

### Configuration

The application reads its database connection details and Flask secret key from environment variables. Do not publish `.env` or share database credentials.

### Project Note

This project was developed for academic demonstration and learning. Historical dataset analysis and live operational records are handled separately. Prediction results are estimates and may differ from actual delivery outcomes.

### Author

MBA – Artificial Intelligence and Machine Learning Project
