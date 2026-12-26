import joblib
import pandas as pd
import requests
import time
import urllib.request
from decimal import Decimal, InvalidOperation
from database.db_config import get_db_connection
from werkzeug.security import check_password_hash

import os
from flask import (
    Flask, render_template, request, redirect,
    url_for, session, send_from_directory,
    send_file, flash, abort
)
from functools import wraps
from werkzeug.security import generate_password_hash, check_password_hash
from io import BytesIO

app = Flask(
    __name__,
    template_folder="app/templates",
    static_folder="app/static"
)
app.secret_key = os.getenv("SECRET_KEY")

# Role-Based Access Control
def role_required(*allowed_roles, methods=None):

    def decorator(view_function):

        @wraps(view_function)
        def wrapped_view(*args, **kwargs):

            if "username" not in session:
                return redirect(url_for("home"))

            # Apply role restrictions only to selected HTTP methods.
            # This allows users with view access to open read-only pages.
            if methods is None or request.method in methods:

                if session.get("role") not in allowed_roles:
                    abort(403)

            return view_function(*args, **kwargs)

        return wrapped_view

    return decorator


# OpenStreetMap Geocoding
_geocode_cache = {}
_last_geocode_request = 0


def geocode_location(location):

    global _last_geocode_request

    if not location:
        return None

    location = location.strip()

    # Reuse previously retrieved coordinates
    if location in _geocode_cache:
        return _geocode_cache[location]

    # Respect Nominatim's public service rate limit
    elapsed = time.time() - _last_geocode_request

    if elapsed < 1.1:
        time.sleep(1.1 - elapsed)

    url = "https://nominatim.openstreetmap.org/search"

    params = {
        "q": f"{location}, India",
        "format": "json",
        "limit": 1
    }

    headers = {
        "User-Agent": "OptiChainRouteOptimizer/1.0 (MBA academic project)"
    }

    try:
        response = requests.get(
            url,
            params=params,
            headers=headers,
            timeout=15
        )

        _last_geocode_request = time.time()

        response.raise_for_status()

        results = response.json()

        if not results:
            return None

        coordinates = (
            float(results[0]["lat"]),
            float(results[0]["lon"])
        )

        _geocode_cache[location] = coordinates

        return coordinates

    except requests.RequestException as error:
        print("Geocoding error:", error)
        return None


# OSRM Road Route Calculation
def calculate_osrm_route(origin_coords, destination_coords):

    if not origin_coords or not destination_coords:
        return None

    # OSRM expects longitude,latitude
    origin = f"{origin_coords[1]},{origin_coords[0]}"
    destination = f"{destination_coords[1]},{destination_coords[0]}"

    url = (
        "https://router.project-osrm.org/route/v1/driving/"
        f"{origin};{destination}"
    )

    params = {
        "overview": "full",
        "geometries": "geojson",
        "steps": "true"
    }

    try:
        response = requests.get(
            url,
            params=params,
            timeout=30
        )

        response.raise_for_status()

        data = response.json()

        if data.get("code") != "Ok" or not data.get("routes"):
            print("OSRM routing error:", data.get("message"))
            return None

        route = data["routes"][0]

        return {
            "distance_km": round(route["distance"] / 1000, 2),
            "duration_minutes": round(route["duration"] / 60, 1),
            "geometry": route["geometry"]
        }

    except requests.RequestException as error:
        print("OSRM connection error:", error)
        return None



@app.route("/Images/<path:filename>")
def serve_project_image(filename):
    image_folder = os.path.join(app.root_path, "Images")
    return send_from_directory(image_folder, filename)



# Load trained delivery-time prediction model
model_path = os.path.join(
    app.root_path,
    "ml_model",
    "delivery_time_model_light.pkl"
)

os.makedirs(os.path.dirname(model_path), exist_ok=True)

if not os.path.exists(model_path):
    model_url = (
        "https://github.com/vaishnavi2693/OptiChain/releases/download/"
        "v1.0.0/delivery_time_model_light.pkl"
    )
    urllib.request.urlretrieve(model_url, model_path)

delivery_model = joblib.load(model_path)


# Login
@app.route("/demo")
def public_demo():
    return redirect(url_for("public_demo_dashboard"))
@app.route("/", methods=["GET", "POST"])
def home():

    if request.method == "POST":

        username = request.form.get("username")
        password = request.form.get("password")
        role = request.form.get("role")

        connection = get_db_connection()
        cursor = connection.cursor()

        try:
            cursor.execute(
                """
                SELECT username, password_hash, role
                FROM users
                WHERE username = %s AND is_active = TRUE
                """,
                (username,)
            )

            user = cursor.fetchone()

        finally:
            cursor.close()
            connection.close()

        if (
            user
            and check_password_hash(user[1], password)
            and user[2] == role
        ):
            session["username"] = user[0]
            session["role"] = user[2]
            session["show_welcome"] = True


            return redirect(url_for("dashboard"))

        return render_template(
            "login.html",
            error="Invalid username, password or role."
        )

    return render_template("login.html")

#Dashboard

@app.route("/dashboard")
def dashboard():
    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor()

    try:
        cursor.execute("SELECT COUNT(*) FROM suppliers")
        total_suppliers = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM procurement")
        total_orders = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM inventory")
        total_products = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM shipments")
        total_shipments = cursor.fetchone()[0]

        cursor.execute(
            "SELECT COUNT(*) FROM prediction_history WHERE username = %s",
            (session["username"],)
        )
        total_predictions = cursor.fetchone()[0]

    
        # Historical Supply Chain Insights from MySQL

        cursor.execute("""
            SELECT
                COUNT(DISTINCT order_id),
                COUNT(DISTINCT shipping_mode),
                ROUND(AVG(actual_shipping_days), 2),
                COUNT(DISTINCT category_name)
            FROM dataco_historical_records
        """)

        (
            historical_orders,
            shipping_modes,
            average_delivery_days,
            product_categories
        ) = cursor.fetchone()

        # Historical Delivery Analytics by Shipping Mode

        cursor.execute("""
            SELECT
                shipping_mode,
                ROUND(AVG(actual_shipping_days), 2)
            FROM dataco_historical_records
            GROUP BY shipping_mode
        """)

        delivery_data = dict(cursor.fetchall())

            # Historical Product Demand by Category

        cursor.execute("""
            SELECT
                category_name,
                SUM(order_item_quantity) AS total_quantity_ordered
            FROM dataco_historical_records
            GROUP BY category_name
            ORDER BY total_quantity_ordered DESC
            LIMIT 10
        """)

        product_demand_data = cursor.fetchall()

                # Historical Order Volume by Market

        cursor.execute("""
            SELECT
                market,
                COUNT(DISTINCT order_id) AS total_orders
            FROM dataco_historical_records
            GROUP BY market
            ORDER BY total_orders DESC
        """)

        market_order_data = cursor.fetchall()

# Historical Order Volume by Region

        cursor.execute("""
            SELECT
                order_region,
                COUNT(DISTINCT order_id) AS total_orders
            FROM dataco_historical_records
            GROUP BY order_region
            ORDER BY total_orders DESC
            LIMIT 10
        """)

        region_order_data = cursor.fetchall()

        # Historical Order Quantity by Customer Segment

        cursor.execute("""
            SELECT
                customer_segment,
                SUM(order_item_quantity) AS total_quantity
            FROM dataco_historical_records
            GROUP BY customer_segment
            ORDER BY total_quantity DESC
        """)

        customer_segment_data = cursor.fetchall()

        # Live Purchase Orders by Supplier

        cursor.execute("""
            SELECT
                s.supplier_name,
                COUNT(p.procurement_id) AS total_orders
            FROM suppliers s
            LEFT JOIN procurement p
                ON s.supplier_id = p.supplier_id
            GROUP BY s.supplier_id, s.supplier_name
            ORDER BY total_orders DESC
        """)

        supplier_order_data = cursor.fetchall()

        # Live Procurement Value by Supplier

        cursor.execute("""
    SELECT
        s.supplier_name,
        COALESCE(SUM(p.total_cost), 0) AS total_value
    FROM suppliers s
    LEFT JOIN procurement p
        ON s.supplier_id = p.supplier_id
    GROUP BY s.supplier_id, s.supplier_name
    ORDER BY total_value DESC
""")

        supplier_value_data = cursor.fetchall()

                # Historical Monthly Product Demand

        cursor.execute("""
            SELECT
                order_month,
                SUM(order_item_quantity) AS total_quantity_ordered
            FROM dataco_historical_records
            GROUP BY order_month
            ORDER BY order_month
        """)

        monthly_demand_data = cursor.fetchall()


    finally:
        cursor.close()
        connection.close()

    return render_template(
        "dashboard.html",
        total_suppliers=total_suppliers,
        total_orders=total_orders,
        total_products=total_products,
        total_shipments=total_shipments,
        total_predictions=total_predictions,
        delivery_data=delivery_data,
        product_demand_data=product_demand_data,
        monthly_demand_data=monthly_demand_data,
        historical_orders=historical_orders,
        shipping_modes=shipping_modes,
        average_delivery_days=average_delivery_days,
        customer_segment_data=customer_segment_data,
        market_order_data=market_order_data,
        region_order_data=region_order_data,
        supplier_order_data=supplier_order_data,
        supplier_value_data=supplier_value_data,
        product_categories=product_categories

    )


# Public Demo Dashboard

@app.route("/demo/dashboard")
def public_demo_dashboard():

    connection = get_db_connection()
    cursor = connection.cursor()

    try:
        # Sample operational data

        cursor.execute("SELECT COUNT(*) FROM suppliers")
        total_suppliers = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM procurement")
        total_orders = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM inventory")
        total_products = cursor.fetchone()[0]

        cursor.execute("SELECT COUNT(*) FROM shipments")
        total_shipments = cursor.fetchone()[0]

        # Historical Supply Chain Insights

        cursor.execute("""
            SELECT
                COUNT(DISTINCT order_id),
                COUNT(DISTINCT shipping_mode),
                ROUND(AVG(actual_shipping_days), 2),
                COUNT(DISTINCT category_name)
            FROM dataco_historical_records
        """)

        (
            historical_orders,
            shipping_modes,
            average_delivery_days,
            product_categories
        ) = cursor.fetchone()

        # Historical Delivery Analytics by Shipping Mode

        cursor.execute("""
            SELECT
                shipping_mode,
                ROUND(AVG(actual_shipping_days), 2)
            FROM dataco_historical_records
            GROUP BY shipping_mode
        """)

        delivery_data = dict(cursor.fetchall())

        # Historical Product Demand by Category

        cursor.execute("""
            SELECT
                category_name,
                SUM(order_item_quantity) AS total_quantity_ordered
            FROM dataco_historical_records
            GROUP BY category_name
            ORDER BY total_quantity_ordered DESC
            LIMIT 10
        """)

        product_demand_data = cursor.fetchall()

        # Historical Order Volume by Market

        cursor.execute("""
            SELECT
                market,
                COUNT(DISTINCT order_id) AS total_orders
            FROM dataco_historical_records
            GROUP BY market
            ORDER BY total_orders DESC
        """)

        market_order_data = cursor.fetchall()

        # Historical Order Volume by Region

        cursor.execute("""
            SELECT
                order_region,
                COUNT(DISTINCT order_id) AS total_orders
            FROM dataco_historical_records
            GROUP BY order_region
            ORDER BY total_orders DESC
            LIMIT 10
        """)

        region_order_data = cursor.fetchall()

        # Historical Order Quantity by Customer Segment

        cursor.execute("""
            SELECT
                customer_segment,
                SUM(order_item_quantity) AS total_quantity
            FROM dataco_historical_records
            GROUP BY customer_segment
            ORDER BY total_quantity DESC
        """)

        customer_segment_data = cursor.fetchall()

        # Sample Purchase Orders by Supplier

        cursor.execute("""
            SELECT
                s.supplier_name,
                COUNT(p.procurement_id) AS total_orders
            FROM suppliers s
            LEFT JOIN procurement p
                ON s.supplier_id = p.supplier_id
            GROUP BY s.supplier_id, s.supplier_name
            ORDER BY total_orders DESC
        """)

        supplier_order_data = cursor.fetchall()

        # Sample Procurement Value by Supplier

        cursor.execute("""
            SELECT
                s.supplier_name,
                COALESCE(SUM(p.total_cost), 0) AS total_value
            FROM suppliers s
            LEFT JOIN procurement p
                ON s.supplier_id = p.supplier_id
            GROUP BY s.supplier_id, s.supplier_name
            ORDER BY total_value DESC
        """)

        supplier_value_data = cursor.fetchall()

        # Historical Monthly Product Demand

        cursor.execute("""
            SELECT
                order_month,
                SUM(order_item_quantity) AS total_quantity_ordered
            FROM dataco_historical_records
            GROUP BY order_month
            ORDER BY order_month
        """)

        monthly_demand_data = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "dashboard.html",
        total_suppliers=total_suppliers,
        total_orders=total_orders,
        total_products=total_products,
        total_shipments=total_shipments,
        total_predictions=None,
        delivery_data=delivery_data,
        product_demand_data=product_demand_data,
        monthly_demand_data=monthly_demand_data,
        historical_orders=historical_orders,
        shipping_modes=shipping_modes,
        average_delivery_days=average_delivery_days,
        customer_segment_data=customer_segment_data,
        market_order_data=market_order_data,
        region_order_data=region_order_data,
        supplier_order_data=supplier_order_data,
        supplier_value_data=supplier_value_data,
        product_categories=product_categories,
        demo_mode=True
    )


# AI Delivery Time Prediction
@app.route("/predict_delivery", methods=["GET", "POST"])
def predict_delivery():

    if "username" not in session:
        return redirect(url_for("home"))

    if request.method == "POST":

        try:
            scheduled_days = int(request.form.get("scheduled_days"))
            quantity = int(request.form.get("quantity"))
            price = float(request.form.get("price"))
            month = int(request.form.get("month"))
            day = int(request.form.get("day"))

            # Validate numeric values
            if scheduled_days < 0:
                raise ValueError("Scheduled days cannot be negative.")

            if quantity < 1:
                raise ValueError("Quantity must be at least 1.")

            if price < 0:
                raise ValueError("Price cannot be negative.")

            if month < 1 or month > 12:
                raise ValueError("Month must be between 1 and 12.")

            if day < 0 or day > 6:
                raise ValueError("Please select a valid day.")

            input_data = pd.DataFrame([{
                "Days for shipment (scheduled)": scheduled_days,
                "Shipping Mode": request.form.get("shipping_mode"),
                "Market": request.form.get("market"),
                "Order Region": request.form.get("region"),
                "Category Name": request.form.get("category"),
                "Customer Segment": request.form.get("segment"),
                "Order Item Quantity": quantity,
                "Product Price": price,
                "Order Month": month,
                "Order Day": day
            }])

            # Generate prediction
            prediction = delivery_model.predict(input_data)[0]
            predicted_days = round(float(prediction), 2)

            # Save prediction in database
            connection = get_db_connection()
            cursor = connection.cursor()

            try:
                cursor.execute(
                    """
                    INSERT INTO prediction_history
                    (username, shipping_mode, market, order_region,
                     category_name, scheduled_days, predicted_days)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        session["username"],
                        request.form.get("shipping_mode"),
                        request.form.get("market"),
                        request.form.get("region"),
                        request.form.get("category"),
                        scheduled_days,
                        predicted_days
                    )
                )

                connection.commit()

            finally:
                cursor.close()
                connection.close()

            return render_template(
                "predict_delivery.html",
                predicted_days=predicted_days
            )

        except ValueError as e:
            return render_template(
                "predict_delivery.html",
                error=str(e)
            )

    return render_template("predict_delivery.html")

# Supplier Management

# Public Demo - Supplier Management (Read Only)

@app.route("/demo/suppliers")
def demo_suppliers():

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            "SELECT * FROM suppliers ORDER BY supplier_id DESC"
        )

        supplier_list = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "suppliers.html",
        suppliers=supplier_list,
        demo_mode=True
    )


# Private supplier
@app.route("/suppliers", methods=["GET", "POST"])
@role_required("Administrator", "Procurement Manager", methods=["POST"])
def suppliers():

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        if request.method == "POST":

            supplier_name = request.form.get("supplier_name")
            contact_person = request.form.get("contact_person")
            email = request.form.get("email")
            phone = request.form.get("phone")
            address = request.form.get("address")
            city = request.form.get("city")
            country = request.form.get("country")
            product_category = request.form.get("product_category")

            cursor.execute(
                """
                INSERT INTO suppliers
                (supplier_name, contact_person, email, phone,
                 address, city, country, product_category)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    supplier_name, contact_person, email, phone,
                    address, city, country, product_category
                )
            )

            connection.commit()

            return redirect(url_for("suppliers"))

        cursor.execute(
            "SELECT * FROM suppliers ORDER BY supplier_id DESC"
        )

        supplier_list = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "suppliers.html",
        suppliers=supplier_list
    )


# Download Supplier Excel Template
@app.route("/supplier_template")
def supplier_template():

    if "username" not in session:
        return redirect(url_for("home"))

    columns = [
        "supplier_name",
        "contact_person",
        "email",
        "phone",
        "address",
        "city",
        "country",
        "product_category",
        "reliability_rating"
    ]

    df = pd.DataFrame(columns=columns)

    output = BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Suppliers")

    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="OptiChain_Supplier_Template.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# Export Supplier Records
@app.route("/export_suppliers")
def export_suppliers():

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT supplier_id, supplier_name, contact_person,
                   email, phone, address, city, country,
                   product_category, reliability_rating
            FROM suppliers
            ORDER BY supplier_id DESC
        """)

        records = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    df = pd.DataFrame(records)

    output = BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Suppliers")

    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="OptiChain_Supplier_Export.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

# Bulk Import Suppliers from Excel or CSV
@app.route("/import_suppliers", methods=["POST"])
def import_suppliers():

    if "username" not in session:
        return redirect(url_for("home"))

    if session.get("role") not in ["Administrator", "Procurement Manager"]:
        flash("You do not have permission to import suppliers.", "danger")
        return redirect(url_for("suppliers"))

    uploaded_file = request.files.get("supplier_file")

    if not uploaded_file or uploaded_file.filename == "":
        flash("Please select an Excel or CSV file.", "danger")
        return redirect(url_for("suppliers"))

    filename = uploaded_file.filename.lower()

    try:
        if filename.endswith(".xlsx"):
            df = pd.read_excel(uploaded_file, engine="openpyxl")
        elif filename.endswith(".csv"):
            df = pd.read_csv(uploaded_file)
        else:
            flash("Only Excel (.xlsx) and CSV files are supported.", "danger")
            return redirect(url_for("suppliers"))

        df.columns = df.columns.astype(str).str.strip().str.lower()

        required_columns = [
            "supplier_name",
            "contact_person",
            "email",
            "phone",
            "address",
            "city",
            "country",
            "product_category",
            "reliability_rating"
        ]

        missing_columns = [
            column for column in required_columns
            if column not in df.columns
        ]

        if missing_columns:
            flash(
                "Missing columns: " + ", ".join(missing_columns),
                "danger"
            )
            return redirect(url_for("suppliers"))

        df = df[required_columns]

        def clean_value(value):
            if pd.isna(value):
                return None
            if isinstance(value, str):
                value = value.strip()
                return value if value else None
            return value

        connection = get_db_connection()
        cursor = connection.cursor()

        try:
            imported = 0
            rejected = []

            for index, row in df.iterrows():

                excel_row = index + 2

                try:
                    supplier_name = clean_value(row["supplier_name"])
                    contact_person = clean_value(row["contact_person"])
                    email = clean_value(row["email"])
                    phone = clean_value(row["phone"])
                    address = clean_value(row["address"])
                    city = clean_value(row["city"])
                    country = clean_value(row["country"])
                    product_category = clean_value(row["product_category"])
                    reliability_rating = clean_value(row["reliability_rating"])

                    if not supplier_name:
                        raise ValueError("Supplier name is required.")

                    if len(str(supplier_name)) > 150:
                        raise ValueError("Supplier name exceeds 150 characters.")

                    if contact_person and len(str(contact_person)) > 100:
                        raise ValueError("Contact person exceeds 100 characters.")

                    if email and len(str(email)) > 100:
                        raise ValueError("Email exceeds 100 characters.")

                    if phone and len(str(phone)) > 20:
                        raise ValueError("Phone exceeds 20 characters.")

                    if city and len(str(city)) > 100:
                        raise ValueError("City exceeds 100 characters.")

                    if country and len(str(country)) > 100:
                        raise ValueError("Country exceeds 100 characters.")

                    if product_category and len(str(product_category)) > 100:
                        raise ValueError("Product category exceeds 100 characters.")

                    if reliability_rating is not None:
                        reliability_rating = float(reliability_rating)

                        if not 0 <= reliability_rating <= 5:
                            raise ValueError(
                                "Reliability rating must be between 0 and 5."
                            )

                    cursor.execute("""
                        INSERT INTO suppliers (
                            supplier_name,
                            contact_person,
                            email,
                            phone,
                            address,
                            city,
                            country,
                            product_category,
                            reliability_rating
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """, (
                        supplier_name,
                        contact_person,
                        email,
                        phone,
                        address,
                        city,
                        country,
                        product_category,
                        reliability_rating
                    ))

                    imported += 1

                except (ValueError, TypeError, OverflowError) as error:
                    rejected.append(f"Row {excel_row}: {error}")

            connection.commit()

        finally:
            cursor.close()
            connection.close()

        flash(
            f"Import completed. {imported} supplier(s) imported; "
            f"{len(rejected)} row(s) rejected.",
            "success" if not rejected else "warning"
        )

        for error in rejected[:10]:
            flash(error, "danger")

        if len(rejected) > 10:
            flash(
                f"{len(rejected) - 10} additional rejected rows were not displayed.",
                "warning"
            )

    except Exception as error:
        flash(f"Unable to process the file: {error}", "danger")

    return redirect(url_for("suppliers"))

# Edit Supplier
@app.route("/edit_supplier/<int:supplier_id>", methods=["GET", "POST"])
@role_required("Administrator", "Procurement Manager")
def edit_supplier(supplier_id):

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        if request.method == "POST":

            cursor.execute(
                """
                UPDATE suppliers
                SET supplier_name = %s,
                    contact_person = %s,
                    email = %s,
                    phone = %s,
                    address = %s,
                    city = %s,
                    country = %s,
                    product_category = %s
                WHERE supplier_id = %s
                """,
                (
                    request.form.get("supplier_name"),
                    request.form.get("contact_person"),
                    request.form.get("email"),
                    request.form.get("phone"),
                    request.form.get("address"),
                    request.form.get("city"),
                    request.form.get("country"),
                    request.form.get("product_category"),
                    supplier_id
                )
            )

            connection.commit()
            return redirect(url_for("suppliers"))

        cursor.execute(
            "SELECT * FROM suppliers WHERE supplier_id = %s",
            (supplier_id,)
        )

        supplier = cursor.fetchone()

        if supplier is None:
            return "Supplier not found", 404

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "edit_supplier.html",
        supplier=supplier
    )


# Delete Supplier
@app.route("/delete_supplier/<int:supplier_id>", methods=["POST"])
@role_required("Administrator", "Procurement Manager")
def delete_supplier(supplier_id):

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor()

    try:
        cursor.execute(
            "DELETE FROM suppliers WHERE supplier_id = %s",
            (supplier_id,)
        )

        connection.commit()

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("suppliers"))


# Procurement Management
# Public Demo - Procurement Management (Read Only)

@app.route("/demo/procurement")
def demo_procurement():

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT supplier_id, supplier_name
            FROM suppliers
            ORDER BY supplier_name
        """)

        supplier_list = cursor.fetchall()

        cursor.execute("""
            SELECT p.*, s.supplier_name
            FROM procurement p
            LEFT JOIN suppliers s
                ON p.supplier_id = s.supplier_id
            ORDER BY p.procurement_id DESC
        """)

        order_list = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "procurement.html",
        suppliers=supplier_list,
        orders=order_list,
        demo_mode=True
    )

#private procurement
@app.route("/procurement", methods=["GET", "POST"])
@role_required("Administrator", "Procurement Manager", methods=["POST"])
def procurement():

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        if request.method == "POST":

            purchase_order_number = request.form.get("purchase_order_number")
            supplier_id = request.form.get("supplier_id")
            order_date = request.form.get("order_date")
            expected_delivery_date = request.form.get("expected_delivery_date") or None
            total_amount = request.form.get("total_amount") or None
            order_status = request.form.get("order_status")

            cursor.execute(
                """
                INSERT INTO procurement
                (
                    purchase_order_number,
                    supplier_id,
                    order_date,
                    expected_delivery_date,
                    total_amount,
                    order_status
                )
                VALUES (%s, %s, %s, %s, %s, %s)
                """,
                (
                    purchase_order_number,
                    supplier_id,
                    order_date,
                    expected_delivery_date,
                    total_amount,
                    order_status
                )
            )

            connection.commit()

            return redirect(url_for("procurement"))

        cursor.execute("SELECT supplier_id, supplier_name FROM suppliers")
        supplier_list = cursor.fetchall()

        cursor.execute(
            """
            SELECT p.*, s.supplier_name
            FROM procurement p
            JOIN suppliers s ON p.supplier_id = s.supplier_id
            ORDER BY p.procurement_id DESC
            """
        )

        order_list = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "procurement.html",
        suppliers=supplier_list,
        orders=order_list
    )


# Download Procurement Excel Template
@app.route("/procurement_template")
def procurement_template():

    if "username" not in session:
        return redirect(url_for("home"))

    columns = [
        "purchase_order_number",
        "supplier_id",
        "order_date",
        "expected_delivery_date",
        "total_amount",
        "order_status"
    ]

    df = pd.DataFrame(columns=columns)

    output = BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Procurement")

    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="OptiChain_Procurement_Template.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# Export Procurement Records
@app.route("/export_procurement")
def export_procurement():

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                p.procurement_id,
                p.purchase_order_number,
                p.supplier_id,
                s.supplier_name,
                p.order_date,
                p.expected_delivery_date,
                p.total_cost,
                p.order_status
            FROM procurement p
            LEFT JOIN suppliers s
                ON p.supplier_id = s.supplier_id
            ORDER BY p.procurement_id DESC
        """)

        records = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    df = pd.DataFrame(records)

    output = BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Procurement")

    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="OptiChain_Procurement_Export.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# Bulk Import Procurement Records from Excel or CSV
@app.route("/import_procurement", methods=["POST"])
def import_procurement():

    if "username" not in session:
        return redirect(url_for("home"))

    if session.get("role") not in ["Administrator", "Procurement Manager"]:
        flash("You do not have permission to import procurement records.", "danger")
        return redirect(url_for("procurement"))

    uploaded_file = request.files.get("procurement_file")

    if not uploaded_file or uploaded_file.filename == "":
        flash("Please select an Excel or CSV file.", "danger")
        return redirect(url_for("procurement"))

    filename = uploaded_file.filename.lower()

    try:
        if filename.endswith(".xlsx"):
            df = pd.read_excel(uploaded_file, engine="openpyxl")
        elif filename.endswith(".csv"):
            df = pd.read_csv(uploaded_file)
        else:
            flash("Only Excel (.xlsx) and CSV files are supported.", "danger")
            return redirect(url_for("procurement"))

        df.columns = df.columns.astype(str).str.strip().str.lower()

        required_columns = [
            "purchase_order_number",
            "supplier_id",
            "order_date",
            "expected_delivery_date",
            "total_amount",
            "order_status"
        ]

        missing_columns = [
            column for column in required_columns
            if column not in df.columns
        ]

        if missing_columns:
            flash(
                "Missing columns: " + ", ".join(missing_columns),
                "danger"
            )
            return redirect(url_for("procurement"))

        df = df[required_columns]

        def clean_value(value):
            if pd.isna(value):
                return None
            if isinstance(value, str):
                value = value.strip()
                return value if value else None
            return value

        connection = get_db_connection()
        cursor = connection.cursor()

        try:
            imported = 0
            rejected = []
            file_po_numbers = set()

            valid_statuses = [
                "Pending",
                "Approved",
                "Ordered",
                "Received",
                "Cancelled"
            ]

            for index, row in df.iterrows():

                excel_row = index + 2

                try:
                    po_number = clean_value(row["purchase_order_number"])
                    supplier_value = clean_value(row["supplier_id"])
                    order_date_value = clean_value(row["order_date"])
                    expected_date_value = clean_value(row["expected_delivery_date"])
                    amount_value = clean_value(row["total_amount"])
                    status_value = clean_value(row["order_status"])

                    # Purchase Order Number
                    if not po_number:
                        raise ValueError("Purchase order number is required.")

                    po_number = str(po_number).strip()

                    if len(po_number) > 50:
                        raise ValueError("Purchase order number exceeds 50 characters.")

                    if po_number in file_po_numbers:
                        raise ValueError("Duplicate purchase order number in uploaded file.")

                    cursor.execute(
                        "SELECT procurement_id FROM procurement WHERE purchase_order_number = %s",
                        (po_number,)
                    )

                    if cursor.fetchone():
                        raise ValueError("Purchase order number already exists in database.")

                    # Supplier ID
                    if supplier_value is None:
                        raise ValueError("Supplier ID is required.")

                    try:
                        supplier_decimal = Decimal(str(supplier_value))
                        if not supplier_decimal.is_finite() or supplier_decimal != supplier_decimal.to_integral_value():
                            raise ValueError()
                        supplier_id = int(supplier_decimal)
                    except (InvalidOperation, ValueError):
                        raise ValueError("Supplier ID must be a valid whole number.")

                    if supplier_id <= 0:
                        raise ValueError("Supplier ID must be greater than zero.")

                    cursor.execute(
                        "SELECT supplier_id FROM suppliers WHERE supplier_id = %s",
                        (supplier_id,)
                    )

                    if not cursor.fetchone():
                        raise ValueError(f"Supplier ID {supplier_id} does not exist.")

                    # Order Date
                    if order_date_value is None:
                        raise ValueError("Order date is required.")

                    try:
                        order_date = pd.to_datetime(
                            order_date_value,
                            errors="raise"
                        ).date()
                    except (ValueError, TypeError):
                        raise ValueError("Invalid order date.")

                    # Expected Delivery Date
                    expected_delivery_date = None

                    if expected_date_value is not None:
                        try:
                            expected_delivery_date = pd.to_datetime(
                                expected_date_value,
                                errors="raise"
                            ).date()
                        except (ValueError, TypeError):
                            raise ValueError("Invalid expected delivery date.")

                    # Total Amount
                    total_amount = None

                    if amount_value is not None:
                        try:
                            total_amount = Decimal(str(amount_value))

                            if not total_amount.is_finite():
                                raise ValueError()

                            if total_amount < 0:
                                raise ValueError()

                            if total_amount > Decimal("9999999999.99"):
                                raise ValueError()

                            if total_amount.as_tuple().exponent < -2:
                                raise ValueError()

                        except (InvalidOperation, ValueError):
                            raise ValueError(
                                "Total amount must be non-negative and have up to 2 decimal places."
                            )

                    # Order Status
                    order_status = status_value or "Pending"

                    if order_status not in valid_statuses:
                        raise ValueError(
                            "Invalid order status. Use Pending, Approved, Ordered, Received or Cancelled."
                        )

                    # Insert Record
                    cursor.execute("""
                        INSERT INTO procurement (
                            purchase_order_number,
                            supplier_id,
                            order_date,
                            expected_delivery_date,
                            total_amount,
                            order_status
                        )
                        VALUES (%s, %s, %s, %s, %s, %s)
                    """, (
                        po_number,
                        supplier_id,
                        order_date,
                        expected_delivery_date,
                        total_amount,
                        order_status
                    ))

                    imported += 1
                    file_po_numbers.add(po_number)

                except (ValueError, TypeError, OverflowError) as error:
                    rejected.append(f"Row {excel_row}: {error}")

            connection.commit()

        finally:
            cursor.close()
            connection.close()

        flash(
            f"Import completed. {imported} purchase order(s) imported; "
            f"{len(rejected)} row(s) rejected.",
            "success" if not rejected else "warning"
        )

        for error in rejected[:10]:
            flash(error, "danger")

        if len(rejected) > 10:
            flash(
                f"{len(rejected) - 10} additional rejected rows were not displayed.",
                "warning"
            )

    except Exception as error:
        flash(f"Unable to process the file: {error}", "danger")

    return redirect(url_for("procurement"))


# Edit Procurement
@app.route("/edit_procurement/<int:procurement_id>", methods=["GET", "POST"])
@role_required("Administrator", "Procurement Manager")
def edit_procurement(procurement_id):

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        if request.method == "POST":

            purchase_order_number = request.form.get("purchase_order_number")
            supplier_id = request.form.get("supplier_id")
            order_date = request.form.get("order_date")
            expected_delivery_date = request.form.get("expected_delivery_date") or None
            total_amount = request.form.get("total_amount") or None
            order_status = request.form.get("order_status")

            cursor.execute(
                """
                UPDATE procurement
                SET purchase_order_number = %s,
                    supplier_id = %s,
                    order_date = %s,
                    expected_delivery_date = %s,
                    total_amount = %s,
                    order_status = %s
                WHERE procurement_id = %s
                """,
                (
                    purchase_order_number,
                    supplier_id,
                    order_date,
                    expected_delivery_date,
                    total_amount,
                    order_status,
                    procurement_id
                )
            )

            connection.commit()
            return redirect(url_for("procurement"))

        cursor.execute(
            "SELECT * FROM procurement WHERE procurement_id = %s",
            (procurement_id,)
        )

        order = cursor.fetchone()

        if order is None:
            return "Purchase order not found", 404

        cursor.execute(
            "SELECT supplier_id, supplier_name FROM suppliers"
        )

        supplier_list = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "edit_procurement.html",
        order=order,
        suppliers=supplier_list
    )


# Delete Procurement
@app.route("/delete_procurement/<int:procurement_id>", methods=["POST"])
@role_required("Administrator", "Procurement Manager")
def delete_procurement(procurement_id):

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor()

    try:
        cursor.execute(
            "DELETE FROM procurement WHERE procurement_id = %s",
            (procurement_id,)
        )

        connection.commit()

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("procurement"))

# Public Demo - Inventory Management (Read Only)

@app.route("/demo/inventory")
def demo_inventory():

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT supplier_id, supplier_name
            FROM suppliers
            ORDER BY supplier_name
        """)

        supplier_list = cursor.fetchall()

        cursor.execute("""
            SELECT i.*, s.supplier_name
            FROM inventory i
            LEFT JOIN suppliers s
                ON i.supplier_id = s.supplier_id
            ORDER BY i.product_id DESC
        """)

        product_list = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "inventory.html",
        suppliers=supplier_list,
        products=product_list,
        demo_mode=True
    )

#privete inventory

# Bulk Import Inventory from Excel or CSV
@app.route("/import_inventory", methods=["POST"])
def import_inventory():

    if "username" not in session:
        return redirect(url_for("home"))

    if session.get("role") not in ["Administrator", "Logistics Manager"]:
        flash("You do not have permission to import inventory.", "danger")
        return redirect(url_for("inventory"))

    uploaded_file = request.files.get("inventory_file")

    if not uploaded_file or uploaded_file.filename == "":
        flash("Please select an Excel or CSV file.", "danger")
        return redirect(url_for("inventory"))

    filename = uploaded_file.filename.lower()

    try:
        if filename.endswith(".xlsx"):
            df = pd.read_excel(uploaded_file, engine="openpyxl")
        elif filename.endswith(".csv"):
            df = pd.read_csv(uploaded_file)
        else:
            flash("Only Excel (.xlsx) and CSV files are supported.", "danger")
            return redirect(url_for("inventory"))

        df.columns = df.columns.astype(str).str.strip().str.lower()

        required_columns = [
            "product_name",
            "product_category",
            "sku",
            "quantity_available",
            "reorder_level",
            "unit_price",
            "warehouse_location",
            "supplier_id"
        ]

        missing_columns = [
            column for column in required_columns
            if column not in df.columns
        ]

        if missing_columns:
            flash(
                "Missing columns: " + ", ".join(missing_columns),
                "danger"
            )
            return redirect(url_for("inventory"))

        df = df[required_columns]

        def clean_value(value):
            if pd.isna(value):
                return None
            if isinstance(value, str):
                value = value.strip()
                return value if value else None
            return value

        connection = get_db_connection()
        cursor = connection.cursor()

        try:
            cursor.execute("""
                SELECT sku
                FROM inventory
                WHERE sku IS NOT NULL
            """)

            existing_skus = {
                str(row[0]).strip().casefold()
                for row in cursor.fetchall()
            }

            cursor.execute("SELECT supplier_id FROM suppliers")
            valid_suppliers = {
                int(row[0]) for row in cursor.fetchall()
            }

            imported = 0
            rejected = []

            file_skus = set()

            for index, row in df.iterrows():

                excel_row = index + 2

                product_name = clean_value(row["product_name"])
                product_category = clean_value(row["product_category"])
                sku = clean_value(row["sku"])
                warehouse_location = clean_value(row["warehouse_location"])

                try:
                    if not product_name:
                        raise ValueError("Product name is required.")

                    if len(str(product_name)) > 150:
                        raise ValueError("Product name exceeds 150 characters.")

                    if product_category and len(str(product_category)) > 100:
                        raise ValueError("Product category exceeds 100 characters.")

                    if sku and len(str(sku)) > 50:
                        raise ValueError("SKU exceeds 50 characters.")

                    if warehouse_location and len(str(warehouse_location)) > 150:
                        raise ValueError("Warehouse location exceeds 150 characters.")

                    if sku:
                        sku_key = str(sku).strip().casefold()

                        if sku_key in existing_skus or sku_key in file_skus:
                            raise ValueError(f"Duplicate SKU: {sku}")

                        file_skus.add(sku_key)

                    quantity = clean_value(row["quantity_available"])
                    reorder_level = clean_value(row["reorder_level"])
                    unit_price = clean_value(row["unit_price"])
                    supplier_id = clean_value(row["supplier_id"])

                    quantity = 0 if quantity is None else int(quantity)
                    reorder_level = 10 if reorder_level is None else int(reorder_level)

                    if quantity < 0:
                        raise ValueError("Quantity cannot be negative.")

                    if reorder_level < 0:
                        raise ValueError("Reorder level cannot be negative.")

                    if unit_price is not None:
                        unit_price = float(unit_price)

                        if unit_price < 0:
                            raise ValueError("Unit price cannot be negative.")

                    if supplier_id is not None:
                        supplier_id = int(supplier_id)

                        if supplier_id not in valid_suppliers:
                            raise ValueError(f"Supplier ID {supplier_id} does not exist.")

                    cursor.execute("""
                        INSERT INTO inventory (
                            product_name,
                            product_category,
                            sku,
                            quantity_available,
                            reorder_level,
                            unit_price,
                            warehouse_location,
                            supplier_id
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    """, (
                        product_name,
                        product_category,
                        sku,
                        quantity,
                        reorder_level,
                        unit_price,
                        warehouse_location,
                        supplier_id
                    ))

                    imported += 1

                except (ValueError, TypeError, OverflowError) as error:
                    rejected.append(f"Row {excel_row}: {error}")

            connection.commit()

        finally:
            cursor.close()
            connection.close()

        flash(
            f"Import completed. {imported} record(s) imported; "
            f"{len(rejected)} row(s) rejected.",
            "success" if not rejected else "warning"
        )

        for error in rejected[:10]:
            flash(error, "danger")

        if len(rejected) > 10:
            flash(
                f"{len(rejected) - 10} additional rejected rows were not displayed.",
                "warning"
            )

    except Exception as error:
        flash(f"Unable to process the file: {error}", "danger")

    return redirect(url_for("inventory"))


# Download Inventory Excel Template
@app.route("/inventory_template")
def inventory_template():

    if "username" not in session:
        return redirect(url_for("home"))

    columns = [
        "product_name",
        "product_category",
        "sku",
        "quantity_available",
        "reorder_level",
        "unit_price",
        "warehouse_location",
        "supplier_id"
    ]

    df = pd.DataFrame(columns=columns)

    output = BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Inventory")

    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="OptiChain_Inventory_Template.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# Export Inventory Records to Excel
@app.route("/export_inventory")
def export_inventory():

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                product_name,
                product_category,
                sku,
                quantity_available,
                reorder_level,
                unit_price,
                warehouse_location,
                supplier_id
            FROM inventory
            ORDER BY product_id DESC
        """)

        records = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    df = pd.DataFrame(records)

    output = BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Inventory")

    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="OptiChain_Inventory_Export.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )

# Inventory Management
@app.route("/inventory", methods=["GET", "POST"])
@role_required("Administrator", "Logistics Manager", methods=["POST"])
def inventory():

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        if request.method == "POST":

            product_name = request.form.get("product_name")
            product_category = request.form.get("product_category")
            sku = request.form.get("sku") or None
            quantity_available = request.form.get("quantity_available") or 0
            reorder_level = request.form.get("reorder_level") or 10
            unit_price = request.form.get("unit_price") or None
            warehouse_location = request.form.get("warehouse_location")
            supplier_id = request.form.get("supplier_id") or None

            cursor.execute(
                """
                INSERT INTO inventory
                (
                    product_name,
                    product_category,
                    sku,
                    quantity_available,
                    reorder_level,
                    unit_price,
                    warehouse_location,
                    supplier_id
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    product_name,
                    product_category,
                    sku,
                    quantity_available,
                    reorder_level,
                    unit_price,
                    warehouse_location,
                    supplier_id
                )
            )

            connection.commit()

            return redirect(url_for("inventory"))

        cursor.execute(
            "SELECT supplier_id, supplier_name FROM suppliers"
        )
        supplier_list = cursor.fetchall()

        cursor.execute(
            """
            SELECT i.*, s.supplier_name
            FROM inventory i
            LEFT JOIN suppliers s
            ON i.supplier_id = s.supplier_id
            ORDER BY i.product_id DESC
            """
        )

        product_list = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "inventory.html",
        suppliers=supplier_list,
        products=product_list
    )


# Edit Inventory
@app.route("/edit_inventory/<int:product_id>", methods=["GET", "POST"])
@role_required("Administrator", "Logistics Manager")
def edit_inventory(product_id):

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        if request.method == "POST":

            cursor.execute(
                """
                UPDATE inventory
                SET product_name = %s,
                    product_category = %s,
                    sku = %s,
                    quantity_available = %s,
                    reorder_level = %s,
                    unit_price = %s,
                    warehouse_location = %s,
                    supplier_id = %s
                WHERE product_id = %s
                """,
                (
                    request.form.get("product_name"),
                    request.form.get("product_category"),
                    request.form.get("sku") or None,
                    request.form.get("quantity_available") or 0,
                    request.form.get("reorder_level") or 10,
                    request.form.get("unit_price") or None,
                    request.form.get("warehouse_location"),
                    request.form.get("supplier_id") or None,
                    product_id
                )
            )

            connection.commit()
            return redirect(url_for("inventory"))

        cursor.execute(
            "SELECT * FROM inventory WHERE product_id = %s",
            (product_id,)
        )

        product = cursor.fetchone()

        if product is None:
            return "Product not found", 404

        cursor.execute(
            "SELECT supplier_id, supplier_name FROM suppliers"
        )

        supplier_list = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "edit_inventory.html",
        product=product,
        suppliers=supplier_list
    )


# Delete Inventory
@app.route("/delete_inventory/<int:product_id>", methods=["POST"])
@role_required("Administrator", "Logistics Manager")
def delete_inventory(product_id):

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor()

    try:
        cursor.execute(
            "DELETE FROM inventory WHERE product_id = %s",
            (product_id,)
        )

        connection.commit()

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("inventory"))


# Shipment Tracking

# Public Demo - Shipment Tracking (Read Only)

@app.route("/demo/shipments")
def demo_shipments():

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                procurement_id,
                purchase_order_number
            FROM procurement
            ORDER BY procurement_id DESC
        """)

        order_list = cursor.fetchall()

        cursor.execute("""
            SELECT
                sh.*,
                p.purchase_order_number
            FROM shipments sh
            LEFT JOIN procurement p
                ON sh.procurement_id = p.procurement_id
            ORDER BY sh.shipment_id DESC
        """)

        shipment_list = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "shipments.html",
        orders=order_list,
        shipments=shipment_list,
        demo_mode=True
    )

#private shipement
@app.route("/shipments", methods=["GET", "POST"])
@role_required("Administrator", "Logistics Manager", methods=["POST"])
def shipments():

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        if request.method == "POST":

            tracking_number = request.form.get("tracking_number")
            procurement_id = request.form.get("procurement_id") or None
            origin = request.form.get("origin")
            destination = request.form.get("destination")
            shipping_mode = request.form.get("shipping_mode")
            shipment_date = request.form.get("shipment_date") or None
            expected_delivery_date = request.form.get("expected_delivery_date") or None
            actual_delivery_date = request.form.get("actual_delivery_date") or None
            shipment_status = request.form.get("shipment_status")

            cursor.execute(
       """
    INSERT INTO shipments
    (
        tracking_number,
        procurement_id,
        origin,
        destination,
        shipping_mode,
        shipment_date,
        expected_delivery_date,
        actual_delivery_date,
        shipment_status
    )
    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
    """,
    (
        tracking_number,
        procurement_id,
        origin,
        destination,
        shipping_mode,
        shipment_date,
        expected_delivery_date,
        actual_delivery_date,
        shipment_status
    )
)

            connection.commit()

            return redirect(url_for("shipments"))

        cursor.execute(
            """
            SELECT procurement_id, purchase_order_number
            FROM procurement
            ORDER BY procurement_id DESC
            """
        )

        order_list = cursor.fetchall()

        cursor.execute(
            """
            SELECT sh.*, p.purchase_order_number
            FROM shipments sh
            LEFT JOIN procurement p
            ON sh.procurement_id = p.procurement_id
            ORDER BY sh.shipment_id DESC
            """
        )

        shipment_list = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "shipments.html",
        orders=order_list,
        shipments=shipment_list
    )



# Edit Shipment
@app.route("/edit_shipment/<int:shipment_id>", methods=["GET", "POST"])
@role_required("Administrator", "Logistics Manager")
def edit_shipment(shipment_id):

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        if request.method == "POST":

            cursor.execute(
                """
                UPDATE shipments
                SET tracking_number = %s,
                    procurement_id = %s,
                    origin = %s,
                    destination = %s,
                    shipping_mode = %s,
                    shipment_date = %s,
                    expected_delivery_date = %s,
                    actual_delivery_date = %s,
                    shipment_status = %s
                WHERE shipment_id = %s
                """,
                (
                    request.form.get("tracking_number"),
                    request.form.get("procurement_id") or None,
                    request.form.get("origin"),
                    request.form.get("destination"),
                    request.form.get("shipping_mode"),
                    request.form.get("shipment_date") or None,
                    request.form.get("expected_delivery_date") or None,
                    request.form.get("actual_delivery_date") or None,
                    request.form.get("shipment_status"),
                    shipment_id
                )
            )

            connection.commit()
            return redirect(url_for("shipments"))

        cursor.execute(
            "SELECT * FROM shipments WHERE shipment_id = %s",
            (shipment_id,)
        )

        shipment = cursor.fetchone()

        if shipment is None:
            return "Shipment not found", 404

        cursor.execute(
            """
            SELECT procurement_id, purchase_order_number
            FROM procurement
            ORDER BY procurement_id DESC
            """
        )

        order_list = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "edit_shipment.html",
        shipment=shipment,
        orders=order_list
    )
# Delete Shipment
@app.route("/delete_shipment/<int:shipment_id>", methods=["POST"])
@role_required("Administrator", "Logistics Manager")
def delete_shipment(shipment_id):
    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor()

    try:
        cursor.execute(
            "DELETE FROM shipments WHERE shipment_id = %s",
            (shipment_id,)
        )
        connection.commit()
    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("shipments"))


# Download Shipment Excel Template
@app.route("/shipment_template")
def shipment_template():
    if "username" not in session:
        return redirect(url_for("home"))

    columns = [
        "tracking_number",
        "procurement_id",
        "origin",
        "destination",
        "shipping_mode",
        "shipment_date",
        "expected_delivery_date",
        "actual_delivery_date",
        "shipment_status"
    ]

    df = pd.DataFrame(columns=columns)
    output = BytesIO()

    with pd.ExcelWriter(output, engine="openpyxl") as writer:
        df.to_excel(writer, index=False, sheet_name="Shipments")

    output.seek(0)

    return send_file(
        output,
        as_attachment=True,
        download_name="shipment_import_template.xlsx",
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


# Export Shipment Records to Excel
@app.route("/export_shipments")
def export_shipments():
    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT
                sh.shipment_id,
                sh.tracking_number,
                sh.procurement_id,
                p.purchase_order_number,
                sh.origin,
                sh.destination,
                sh.shipping_mode,
                sh.shipment_date,
                sh.expected_delivery_date,
                sh.actual_delivery_date,
                sh.shipment_status,
                sh.actual_shipping_days,
                sh.created_at
            FROM shipments sh
            LEFT JOIN procurement p
                ON sh.procurement_id = p.procurement_id
            ORDER BY sh.shipment_id DESC
        """)

        records = cursor.fetchall()
        df = pd.DataFrame(records)

        output = BytesIO()

        with pd.ExcelWriter(output, engine="openpyxl") as writer:
            df.to_excel(writer, index=False, sheet_name="Shipments")

        output.seek(0)

        return send_file(
            output,
            as_attachment=True,
            download_name="shipment_records.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        )

    finally:
        cursor.close()
        connection.close()


# Import Shipment Records from Excel or CSV
@app.route("/import_shipments", methods=["POST"])
def import_shipments():
    if "username" not in session:
        return redirect(url_for("home"))

    if session.get("role") not in ["Administrator", "Logistics Manager"]:
        flash("You do not have permission to import shipment records.", "danger")
        return redirect(url_for("shipments"))

    uploaded_file = request.files.get("shipment_file")

    if not uploaded_file or uploaded_file.filename == "":
        flash("Please select an Excel or CSV file.", "danger")
        return redirect(url_for("shipments"))

    filename = uploaded_file.filename.lower()

    try:
        if filename.endswith(".xlsx"):
            df = pd.read_excel(uploaded_file)
        elif filename.endswith(".csv"):
            df = pd.read_csv(uploaded_file)
        else:
            flash("Only Excel (.xlsx) and CSV (.csv) files are supported.", "danger")
            return redirect(url_for("shipments"))

        required_columns = [
            "tracking_number",
            "procurement_id",
            "origin",
            "destination",
            "shipping_mode",
            "shipment_date",
            "expected_delivery_date",
            "actual_delivery_date",
            "shipment_status"
        ]

        missing_columns = [
            column for column in required_columns
            if column not in df.columns
        ]

        if missing_columns:
            flash(
                "Missing columns: " + ", ".join(missing_columns),
                "danger"
            )
            return redirect(url_for("shipments"))

        connection = get_db_connection()
        cursor = connection.cursor()

        imported_count = 0
        errors = []

        valid_statuses = [
            "Pending",
            "In Transit",
            "Delivered",
            "Delayed",
            "Cancelled"
        ]

        valid_shipping_modes = [
            "Standard Class",
            "Second Class",
            "First Class",
            "Same Day"
        ]

        def clean_value(value):
            if pd.isna(value):
                return None
            value = str(value).strip()
            return value if value else None

        def clean_date(value):
            if pd.isna(value) or str(value).strip() == "":
                return None
            return pd.to_datetime(value, errors="raise").date()

        try:
            for index, row in df.iterrows():
                row_number = index + 2

                try:
                    tracking_number = clean_value(row["tracking_number"])

                    if not tracking_number:
                        raise ValueError("Tracking number is required.")

                    if len(tracking_number) > 50:
                        raise ValueError("Tracking number cannot exceed 50 characters.")

                    procurement_value = clean_value(row["procurement_id"])
                    procurement_id = None

                    if procurement_value is not None:
                        procurement_number = float(procurement_value)

                        if not procurement_number.is_integer():
                            raise ValueError("Procurement ID must be a whole number.")

                        procurement_id = int(procurement_number)

                        cursor.execute(
                            "SELECT procurement_id FROM procurement WHERE procurement_id = %s",
                            (procurement_id,)
                        )

                        if not cursor.fetchone():
                            raise ValueError(
                                f"Procurement ID {procurement_id} does not exist."
                            )

                    origin = clean_value(row["origin"])
                    destination = clean_value(row["destination"])
                    shipping_mode = clean_value(row["shipping_mode"])
                    shipment_status = clean_value(row["shipment_status"]) or "Pending"

                    if origin and len(origin) > 150:
                        raise ValueError("Origin cannot exceed 150 characters.")

                    if destination and len(destination) > 150:
                        raise ValueError("Destination cannot exceed 150 characters.")

                    if shipping_mode and len(shipping_mode) > 50:
                        raise ValueError("Shipping mode cannot exceed 50 characters.")

                    if shipping_mode and shipping_mode not in valid_shipping_modes:
                        raise ValueError(
                            "Invalid shipping mode. Use Standard Class, Second Class, First Class or Same Day."
                        )

                    if shipment_status not in valid_statuses:
                        raise ValueError(
                            "Invalid shipment status. Use Pending, In Transit, Delivered, Delayed or Cancelled."
                        )

                    shipment_date = clean_date(row["shipment_date"])
                    expected_delivery_date = clean_date(row["expected_delivery_date"])
                    actual_delivery_date = clean_date(row["actual_delivery_date"])

                    cursor.execute(
                        "SELECT shipment_id FROM shipments WHERE tracking_number = %s",
                        (tracking_number,)
                    )

                    if cursor.fetchone():
                        raise ValueError(
                            f"Tracking number '{tracking_number}' already exists."
                        )

                    cursor.execute("""
                        INSERT INTO shipments (
                            tracking_number,
                            procurement_id,
                            origin,
                            destination,
                            shipping_mode,
                            shipment_date,
                            expected_delivery_date,
                            actual_delivery_date,
                            shipment_status
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """, (
                        tracking_number,
                        procurement_id,
                        origin,
                        destination,
                        shipping_mode,
                        shipment_date,
                        expected_delivery_date,
                        actual_delivery_date,
                        shipment_status
                    ))

                    imported_count += 1

                except Exception as row_error:
                    errors.append(f"Row {row_number}: {str(row_error)}")

            connection.commit()

        except Exception:
            connection.rollback()
            raise

        finally:
            cursor.close()
            connection.close()

        if imported_count:
            flash(
                f"{imported_count} shipment record(s) imported successfully.",
                "success"
            )

        if errors:
            flash(
                f"{len(errors)} row(s) could not be imported. " +
                " | ".join(errors[:10]),
                "warning"
            )

        if imported_count == 0 and not errors:
            flash("The uploaded file contains no shipment records.", "warning")

    except Exception as e:
        flash(f"Import failed: {str(e)}", "danger")

    return redirect(url_for("shipments"))


#Route Optimization
@app.route("/route_optimization", methods=["GET", "POST"])
def route_optimization():

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    route_shipment = None
    shipment_list = []
    route_result = None
    route_error = None

    try:
        # Retrieve shipments with valid origin and destination
        cursor.execute("""
            SELECT
                shipment_id,
                tracking_number,
                origin,
                destination,
                shipping_mode,
                shipment_date,
                expected_delivery_date,
                shipment_status
            FROM shipments
            WHERE origin IS NOT NULL
              AND origin != ''
              AND destination IS NOT NULL
              AND destination != ''
            ORDER BY shipment_id DESC
        """)

        shipment_list = cursor.fetchall()

        if request.method == "POST":

            selected_id = request.form.get("shipment_id")

            # Retrieve selected shipment
            cursor.execute("""
                SELECT
                    shipment_id,
                    tracking_number,
                    origin,
                    destination,
                    shipping_mode,
                    shipment_date,
                    expected_delivery_date,
                    shipment_status
                FROM shipments
                WHERE shipment_id = %s
                  AND origin IS NOT NULL
                  AND origin != ''
                  AND destination IS NOT NULL
                  AND destination != ''
            """, (selected_id,))

            route_shipment = cursor.fetchone()

            if route_shipment:

                print("Calculating route for:",
                      route_shipment["origin"],
                      "to",
                      route_shipment["destination"])

                # Convert locations into coordinates
                origin_coords = geocode_location(
                    route_shipment["origin"]
                )

                destination_coords = geocode_location(
                    route_shipment["destination"]
                )

                if origin_coords and destination_coords:

                    print("Origin coordinates:", origin_coords)
                    print("Destination coordinates:", destination_coords)

                    # Calculate road route using OSRM
                    route_result = calculate_osrm_route(
                        origin_coords,
                        destination_coords
                    )

                    if route_result:
                        print("Route calculated successfully:",
                              route_result["distance_km"], "km")
                    else:
                        route_error = (
                            "Unable to calculate the road route. "
                            "Please try again later."
                        )

                else:
                    route_error = (
                        "Unable to find coordinates for the origin "
                        "or destination. Please check the location names."
                    )

            else:
                route_error = "Selected shipment was not found."

    except Exception as error:

        print("Route optimization error:", error)

        route_error = (
            "An error occurred while calculating the route. "
            "Please check the application terminal."
        )

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "route_optimization.html",
        shipments=shipment_list,
        route_shipment=route_shipment,
        route_result=route_result,
        route_error=route_error
    )

# Public Demo - Route Optimization
@app.route("/demo/route-optimization", methods=["GET", "POST"])
def demo_route_optimization():

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    route_shipment = None
    shipment_list = []
    route_result = None
    route_error = None

    try:
        # Retrieve sample shipments with valid origin and destination
        cursor.execute("""
            SELECT
                shipment_id,
                tracking_number,
                origin,
                destination,
                shipping_mode,
                shipment_date,
                expected_delivery_date,
                shipment_status
            FROM shipments
            WHERE origin IS NOT NULL
              AND origin != ''
              AND destination IS NOT NULL
              AND destination != ''
            ORDER BY shipment_id DESC
        """)

        shipment_list = cursor.fetchall()

        if request.method == "POST":

            selected_id = request.form.get("shipment_id")

            cursor.execute("""
                SELECT
                    shipment_id,
                    tracking_number,
                    origin,
                    destination,
                    shipping_mode,
                    shipment_date,
                    expected_delivery_date,
                    shipment_status
                FROM shipments
                WHERE shipment_id = %s
                  AND origin IS NOT NULL
                  AND origin != ''
                  AND destination IS NOT NULL
                  AND destination != ''
            """, (selected_id,))

            route_shipment = cursor.fetchone()

            if route_shipment:

                origin_coords = geocode_location(
                    route_shipment["origin"]
                )

                destination_coords = geocode_location(
                    route_shipment["destination"]
                )

                if origin_coords and destination_coords:

                    route_result = calculate_osrm_route(
                        origin_coords,
                        destination_coords
                    )

                    if not route_result:
                        route_error = (
                            "Unable to calculate the road route. "
                            "Please try again later."
                        )

                else:
                    route_error = (
                        "Unable to find coordinates for the origin "
                        "or destination. Please check the location names."
                    )

            else:
                route_error = "Selected shipment was not found."

    except Exception as error:

        print("Public route optimization error:", error)

        route_error = (
            "An error occurred while calculating the route. "
            "Please try again later."
        )

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "route_optimization.html",
        shipments=shipment_list,
        route_shipment=route_shipment,
        route_result=route_result,
        route_error=route_error,
        demo_mode=True
    )

# Historical Records Management

# Public Demo - Historical Records (Read Only)

@app.route("/demo/historical-records")
def demo_historical_records():

    search_term = request.args.get("search", "").strip()
    shipping_mode = request.args.get("shipping_mode", "").strip()
    market = request.args.get("market", "").strip()
    category = request.args.get("category", "").strip()
    customer_segment = request.args.get("customer_segment", "").strip()
    order_month = request.args.get("order_month", "").strip()

    page = max(request.args.get("page", 1, type=int), 1)
    per_page = 20
    offset = (page - 1) * per_page

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        # Retrieve filter options

        cursor.execute("""
            SELECT DISTINCT shipping_mode
            FROM dataco_historical_records
            WHERE shipping_mode IS NOT NULL
            ORDER BY shipping_mode
        """)
        shipping_modes = cursor.fetchall()

        cursor.execute("""
            SELECT DISTINCT market
            FROM dataco_historical_records
            WHERE market IS NOT NULL
            ORDER BY market
        """)
        markets = cursor.fetchall()

        cursor.execute("""
            SELECT DISTINCT category_name
            FROM dataco_historical_records
            WHERE category_name IS NOT NULL
            ORDER BY category_name
        """)
        categories = cursor.fetchall()

        cursor.execute("""
            SELECT DISTINCT customer_segment
            FROM dataco_historical_records
            WHERE customer_segment IS NOT NULL
            ORDER BY customer_segment
        """)
        customer_segments = cursor.fetchall()

        cursor.execute("""
            SELECT DISTINCT order_month
            FROM dataco_historical_records
            WHERE order_month IS NOT NULL
            ORDER BY order_month
        """)
        months = cursor.fetchall()

        # Historical Dataset Summary

        cursor.execute("""
            SELECT
                COUNT(*) AS total_historical_records,
                COUNT(DISTINCT order_id) AS unique_orders,
                ROUND(AVG(actual_shipping_days), 2) AS average_shipping_days,
                COUNT(DISTINCT shipping_mode) AS total_shipping_modes,
                COUNT(DISTINCT category_name) AS total_categories
            FROM dataco_historical_records
        """)

        summary = cursor.fetchone()

        # Build search and filter conditions

        conditions = []
        values = []

        if search_term:
            search_value = f"%{search_term}%"

            conditions.append("""
                (
                    CAST(order_id AS CHAR) LIKE %s
                    OR shipping_mode LIKE %s
                    OR market LIKE %s
                    OR order_region LIKE %s
                    OR category_name LIKE %s
                    OR customer_segment LIKE %s
                )
            """)

            values.extend([search_value] * 6)

        if shipping_mode:
            conditions.append("shipping_mode = %s")
            values.append(shipping_mode)

        if market:
            conditions.append("market = %s")
            values.append(market)

        if category:
            conditions.append("category_name = %s")
            values.append(category)

        if customer_segment:
            conditions.append("customer_segment = %s")
            values.append(customer_segment)

        if order_month:
            conditions.append("order_month = %s")
            values.append(order_month)

        where_clause = ""

        if conditions:
            where_clause = " WHERE " + " AND ".join(conditions)

        # Count matching records

        cursor.execute(
            "SELECT COUNT(*) AS total FROM dataco_historical_records"
            + where_clause,
            tuple(values)
        )

        total_records = cursor.fetchone()["total"]

        # Calculate pagination

        total_pages = (total_records + per_page - 1) // per_page
        page = min(page, max(total_pages, 1))
        offset = (page - 1) * per_page

        # Retrieve current page

        cursor.execute(
            """
            SELECT *
            FROM dataco_historical_records
            """
            + where_clause +
            """
            ORDER BY record_id DESC
            LIMIT %s OFFSET %s
            """,
            tuple(values) + (per_page, offset)
        )

        records = cursor.fetchall()

        page_numbers = list(
            range(
                max(1, page - 2),
                min(total_pages, page + 2) + 1
            )
        )

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "historical_records.html",
        records=records,
        search_term=search_term,
        page=page,
        total_pages=total_pages,
        total_records=total_records,
        summary=summary,
        page_numbers=page_numbers,
        shipping_modes=shipping_modes,
        markets=markets,
        categories=categories,
        customer_segments=customer_segments,
        months=months,
        selected_shipping_mode=shipping_mode,
        selected_market=market,
        selected_category=category,
        selected_customer_segment=customer_segment,
        selected_order_month=order_month,
        demo_mode=True
    )
# Public Demo - Historical Record Details (Read Only)

@app.route("/demo/historical-records/<int:record_id>")
def demo_view_historical_record(record_id):

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT *
            FROM dataco_historical_records
            WHERE record_id = %s
        """, (record_id,))

        record = cursor.fetchone()

    finally:
        cursor.close()
        connection.close()

    if not record:
        return redirect(url_for("demo_historical_records"))

    return render_template(
        "view_historical_record.html",
        record=record,
        demo_mode=True
    )

#private historical record
@app.route("/historical_records")
def historical_records():

    if "username" not in session:
        return redirect(url_for("home"))

    search_term = request.args.get("search", "").strip()
    shipping_mode = request.args.get("shipping_mode", "").strip()
    market = request.args.get("market", "").strip()
    category = request.args.get("category", "").strip()
    customer_segment = request.args.get("customer_segment", "").strip()
    order_month = request.args.get("order_month", "").strip()

    page = max(request.args.get("page", 1, type=int), 1)
    per_page = 20
    offset = (page - 1) * per_page

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        # Retrieve filter options
        cursor.execute("""
            SELECT DISTINCT shipping_mode
            FROM dataco_historical_records
            WHERE shipping_mode IS NOT NULL
            ORDER BY shipping_mode
        """)
        shipping_modes = cursor.fetchall()

        cursor.execute("""
            SELECT DISTINCT market
            FROM dataco_historical_records
            WHERE market IS NOT NULL
            ORDER BY market
        """)
        markets = cursor.fetchall()

        cursor.execute("""
            SELECT DISTINCT category_name
            FROM dataco_historical_records
            WHERE category_name IS NOT NULL
            ORDER BY category_name
        """)
        categories = cursor.fetchall()

        cursor.execute("""
            SELECT DISTINCT customer_segment
            FROM dataco_historical_records
            WHERE customer_segment IS NOT NULL
            ORDER BY customer_segment
        """)
        customer_segments = cursor.fetchall()

        cursor.execute("""
            SELECT DISTINCT order_month
            FROM dataco_historical_records
            WHERE order_month IS NOT NULL
            ORDER BY order_month
        """)
        months = cursor.fetchall()

                # Historical Dataset Summary
        cursor.execute("""
            SELECT
                COUNT(*) AS total_historical_records,
                COUNT(DISTINCT order_id) AS unique_orders,
                ROUND(AVG(actual_shipping_days), 2) AS average_shipping_days,
                COUNT(DISTINCT shipping_mode) AS total_shipping_modes,
                COUNT(DISTINCT category_name) AS total_categories
            FROM dataco_historical_records
        """)

        summary = cursor.fetchone()

        # Build search and filter conditions
        conditions = []
        values = []

        if search_term:
            search_value = f"%{search_term}%"
            conditions.append("""
                (
                    CAST(order_id AS CHAR) LIKE %s
                    OR shipping_mode LIKE %s
                    OR market LIKE %s
                    OR order_region LIKE %s
                    OR category_name LIKE %s
                    OR customer_segment LIKE %s
                )
            """)
            values.extend([search_value] * 6)

        if shipping_mode:
            conditions.append("shipping_mode = %s")
            values.append(shipping_mode)

        if market:
            conditions.append("market = %s")
            values.append(market)

        if category:
            conditions.append("category_name = %s")
            values.append(category)

        if customer_segment:
            conditions.append("customer_segment = %s")
            values.append(customer_segment)

        if order_month:
            conditions.append("order_month = %s")
            values.append(order_month)

        where_clause = ""
        if conditions:
            where_clause = " WHERE " + " AND ".join(conditions)

        # Count matching records
        cursor.execute(
            "SELECT COUNT(*) AS total FROM dataco_historical_records"
            + where_clause,
            tuple(values)
        )
        total_records = cursor.fetchone()["total"]

        # Retrieve current page
        cursor.execute(
            """
            SELECT *
            FROM dataco_historical_records
            """
            + where_clause +
            """
            ORDER BY record_id DESC
            LIMIT %s OFFSET %s
            """,
            tuple(values) + (per_page, offset)
        )

        records = cursor.fetchall()

        total_pages = (total_records + per_page - 1) // per_page
        page = min(page, max(total_pages, 1))

        # Recalculate offset if requested page is out of range
        if page != request.args.get("page", 1, type=int):
            offset = (page - 1) * per_page

            cursor.execute(
                """
                SELECT *
                FROM dataco_historical_records
                """
                + where_clause +
                """
                ORDER BY record_id DESC
                LIMIT %s OFFSET %s
                """,
                tuple(values) + (per_page, offset)
            )
            records = cursor.fetchall()

        page_numbers = list(
            range(
                max(1, page - 2),
                min(total_pages, page + 2) + 1
            )
        )

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "historical_records.html",
        records=records,
        search_term=search_term,
        page=page,
        total_pages=total_pages,
        total_records=total_records,
        summary=summary,
        page_numbers=page_numbers,
        shipping_modes=shipping_modes,
        markets=markets,
        categories=categories,
        customer_segments=customer_segments,
        months=months,
        selected_shipping_mode=shipping_mode,
        selected_market=market,
        selected_category=category,
        selected_customer_segment=customer_segment,
        selected_order_month=order_month
    )

# Export Historical Records (CSV / Excel)
@app.route("/export_historical_records/<file_format>")
def export_historical_records(file_format):

    if "username" not in session:
        return redirect(url_for("home"))

    file_format = file_format.lower()

    if file_format not in ["csv", "excel"]:
        abort(404)

    # Read the same filters used by Historical Records
    search_term = request.args.get("search", "").strip()
    shipping_mode = request.args.get("shipping_mode", "").strip()
    market = request.args.get("market", "").strip()
    category = request.args.get("category", "").strip()
    customer_segment = request.args.get("customer_segment", "").strip()
    order_month = request.args.get("order_month", "").strip()

    conditions = []
    values = []

    if search_term:
        search_value = f"%{search_term}%"
        conditions.append("""
            (
                CAST(order_id AS CHAR) LIKE %s
                OR shipping_mode LIKE %s
                OR market LIKE %s
                OR order_region LIKE %s
                OR category_name LIKE %s
                OR customer_segment LIKE %s
            )
        """)
        values.extend([search_value] * 6)

    if shipping_mode:
        conditions.append("shipping_mode = %s")
        values.append(shipping_mode)

    if market:
        conditions.append("market = %s")
        values.append(market)

    if category:
        conditions.append("category_name = %s")
        values.append(category)

    if customer_segment:
        conditions.append("customer_segment = %s")
        values.append(customer_segment)

    if order_month:
        conditions.append("order_month = %s")
        values.append(order_month)

    where_clause = ""
    if conditions:
        where_clause = " WHERE " + " AND ".join(conditions)

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT *
            FROM dataco_historical_records
            """
            + where_clause +
            """
            ORDER BY record_id DESC
            """,
            tuple(values)
        )

        records = cursor.fetchall()
        columns = [column[0] for column in cursor.description]

        df = pd.DataFrame(records, columns=columns)

        if file_format == "csv":

            output = BytesIO(
                df.to_csv(index=False).encode("utf-8-sig")
            )

            return send_file(
                output,
                mimetype="text/csv",
                as_attachment=True,
                download_name="OptiChain_Historical_Records.csv"
            )

        else:

            output = BytesIO()
            df.to_excel(output, index=False)
            output.seek(0)

            return send_file(
                output,
                mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                as_attachment=True,
                download_name="OptiChain_Historical_Records.xlsx"
            )

    finally:
        cursor.close()
        connection.close()

# View Historical Record Details
@app.route("/historical_records/<int:record_id>")
def view_historical_record(record_id):

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute("""
            SELECT *
            FROM dataco_historical_records
            WHERE record_id = %s
        """, (record_id,))

        record = cursor.fetchone()

    finally:
        cursor.close()
        connection.close()

    if not record:
        return redirect(url_for("historical_records"))

    return render_template(
        "view_historical_record.html",
        record=record
    )

# Logout
@app.route("/logout")
def logout():

    session.clear()
    return redirect(url_for("home"))

# AI Prediction History
@app.route("/prediction_history")
def prediction_history():

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor(dictionary=True)

    try:
        cursor.execute(
            """
            SELECT * FROM prediction_history
            WHERE username = %s
            ORDER BY prediction_id DESC
            """,
            (session["username"],)
        )

        history = cursor.fetchall()

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "prediction_history.html",
        history=history
    )


# Delete AI Prediction
@app.route("/delete_prediction/<int:prediction_id>", methods=["POST"])
def delete_prediction(prediction_id):

    if "username" not in session:
        return redirect(url_for("home"))

    if session.get("role") != "Administrator":
        return redirect(url_for("prediction_history"))

    connection = get_db_connection()
    cursor = connection.cursor()

    try:
        cursor.execute(
            "DELETE FROM prediction_history WHERE prediction_id = %s",
            (prediction_id,)
        )
        connection.commit()

    finally:
        cursor.close()
        connection.close()

    return redirect(url_for("prediction_history"))

# AI Model Performance
@app.route("/model_performance")
def model_performance():

    if "username" not in session:
        return redirect(url_for("home"))

    return render_template("model_performance.html")


# AI Delivery Intelligence

# Public Demo - AI Delivery Intelligence
@app.route("/demo/ai-delivery-intelligence", methods=["GET", "POST"])
def demo_ai_delivery_intelligence():

    predicted_days = None
    error = None

    if request.method == "POST":
        try:
            scheduled_days = int(request.form.get("scheduled_days"))
            quantity = int(request.form.get("quantity"))
            price = float(request.form.get("price"))
            month = int(request.form.get("month"))
            day = int(request.form.get("day"))

            if scheduled_days < 0:
                raise ValueError("Scheduled days cannot be negative.")

            if quantity < 1:
                raise ValueError("Quantity must be at least 1.")

            if price < 0:
                raise ValueError("Price cannot be negative.")

            if month < 1 or month > 12:
                raise ValueError("Month must be between 1 and 12.")

            if day < 0 or day > 6:
                raise ValueError("Please select a valid day.")

            input_data = pd.DataFrame([{
                "Days for shipment (scheduled)": scheduled_days,
                "Shipping Mode": request.form.get("shipping_mode"),
                "Market": request.form.get("market"),
                "Order Region": request.form.get("region"),
                "Category Name": request.form.get("category"),
                "Customer Segment": request.form.get("segment"),
                "Order Item Quantity": quantity,
                "Product Price": price,
                "Order Month": month,
                "Order Day": day
            }])

            prediction = delivery_model.predict(input_data)[0]
            predicted_days = round(float(prediction), 2)

        except ValueError as e:
            error = str(e)

        except Exception as e:
            error = f"Unable to generate prediction: {e}"

    return render_template(
        "ai_delivery_intelligence.html",
        total_predictions=None,
        average_predicted_days=None,
        recent_history=[],
        predicted_days=predicted_days,
        error=error,
        demo_mode=True
    )

#Private ai delivery intelligence
@app.route("/ai_delivery_intelligence", methods=["GET", "POST"])
@role_required("Administrator", methods=["POST"])
def ai_delivery_intelligence():
    if "username" not in session:
        return redirect(url_for("home"))

    predicted_days = None
    error = None

    # Handle delivery prediction form
    if request.method == "POST":
        try:
            scheduled_days = int(request.form.get("scheduled_days"))
            quantity = int(request.form.get("quantity"))
            price = float(request.form.get("price"))
            month = int(request.form.get("month"))
            day = int(request.form.get("day"))

            if scheduled_days < 0:
                raise ValueError("Scheduled days cannot be negative.")

            if quantity < 1:
                raise ValueError("Quantity must be at least 1.")

            if price < 0:
                raise ValueError("Price cannot be negative.")

            if month < 1 or month > 12:
                raise ValueError("Month must be between 1 and 12.")

            if day < 0 or day > 6:
                raise ValueError("Please select a valid day.")

            input_data = pd.DataFrame([{
                "Days for shipment (scheduled)": scheduled_days,
                "Shipping Mode": request.form.get("shipping_mode"),
                "Market": request.form.get("market"),
                "Order Region": request.form.get("region"),
                "Category Name": request.form.get("category"),
                "Customer Segment": request.form.get("segment"),
                "Order Item Quantity": quantity,
                "Product Price": price,
                "Order Month": month,
                "Order Day": day
            }])

            prediction = delivery_model.predict(input_data)[0]
            predicted_days = round(float(prediction), 2)

            # Save prediction in MySQL
            prediction_connection = get_db_connection()
            prediction_cursor = prediction_connection.cursor()

            try:
                prediction_cursor.execute(
                    """
                    INSERT INTO prediction_history
                    (username, shipping_mode, market, order_region,
                     category_name, scheduled_days, predicted_days)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        session["username"],
                        request.form.get("shipping_mode"),
                        request.form.get("market"),
                        request.form.get("region"),
                        request.form.get("category"),
                        scheduled_days,
                        predicted_days
                    )
                )

                prediction_connection.commit()

            finally:
                prediction_cursor.close()
                prediction_connection.close()

        except ValueError as e:
            error = str(e)

        except Exception as e:
            error = f"Unable to generate prediction: {e}"

    # Load dashboard summary and recent history
    connection = None
    cursor = None

    try:
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute(
            """
            SELECT
                COUNT(*) AS total_predictions,
                COALESCE(AVG(predicted_days), 0) AS average_predicted_days
            FROM prediction_history
            WHERE username = %s
            """,
            (session["username"],)
        )

        summary = cursor.fetchone()

        cursor.execute(
            """
            SELECT *
            FROM prediction_history
            WHERE username = %s
            ORDER BY prediction_id DESC
            LIMIT 5
            """,
            (session["username"],)
        )

        recent_history = cursor.fetchall()

        return render_template(
            "ai_delivery_intelligence.html",
            total_predictions=summary["total_predictions"],
            average_predicted_days=round(
                float(summary["average_predicted_days"]), 2
            ),
            recent_history=recent_history,
            predicted_days=predicted_days,
            error=error
        )

    except Exception as e:
        return f"Error loading AI Delivery Intelligence: {e}"

    finally:
        if cursor:
            cursor.close()

        if connection:
            connection.close()


# Shipment Delay Analysis
@app.route("/shipment_analysis")
def shipment_analysis():

    if "username" not in session:
        return redirect(url_for("home"))

    connection = get_db_connection()
    cursor = connection.cursor()

    try:
        cursor.execute("""
            SELECT
                COUNT(*),
                SUM(
                    CASE
                        WHEN shipment_status = 'Delivered'
                        AND actual_delivery_date IS NOT NULL
                        AND expected_delivery_date IS NOT NULL
                        AND actual_delivery_date <= expected_delivery_date
                        THEN 1 ELSE 0
                    END
                ),
                SUM(
                    CASE
                        WHEN shipment_status = 'Delayed'
                        OR (
                            shipment_status = 'Delivered'
                            AND actual_delivery_date IS NOT NULL
                            AND expected_delivery_date IS NOT NULL
                            AND actual_delivery_date > expected_delivery_date
                        )
                        THEN 1 ELSE 0
                    END
                )
            FROM shipments
        """)

        result = cursor.fetchone()

        total_shipments = result[0] or 0
        on_time_shipments = result[1] or 0
        delayed_shipments = result[2] or 0

    finally:
        cursor.close()
        connection.close()

    return render_template(
        "shipment_analysis.html",
        total_shipments=total_shipments,
        on_time_shipments=on_time_shipments,
        delayed_shipments=delayed_shipments
    )

# AI Demand Inventory
@app.route("/ai_demand_inventory")
def ai_demand_inventory():

    if "username" not in session:
        return redirect(url_for("home"))

    connection = None

    try:
        # Read prepared historical demand data
        df = pd.read_csv("dataset/monthly_demand_data.csv")

        df["category"] = df["category"].astype(str).str.strip()
        df["month"] = pd.to_datetime(df["month"], errors="coerce")
        df["demand"] = pd.to_numeric(
            df["demand"], errors="coerce"
        ).fillna(0)

        df = df.dropna(subset=["month"])

        # Prepare monthly historical demand
        monthly_demand = (
            df.groupby(["month", "category"])["demand"]
            .sum()
            .reset_index()
        )

        monthly_labels = (
            monthly_demand["month"]
            .drop_duplicates()
            .sort_values()
            .dt.strftime("%b %Y")
            .tolist()
        )

        categories = sorted(
            monthly_demand["category"].unique().tolist()
        )

        # Prepare complete category summary
        full_category_summary = (
            monthly_demand.groupby("category")
            .agg(
                total_demand=("demand", "sum"),
                average_monthly_demand=("demand", "mean"),
                active_months=("demand", lambda x: (x > 0).sum())
            )
            .reset_index()
            .sort_values("total_demand", ascending=False)
        )

        # Total demand must include every category
        total_historical_demand = float(
            full_category_summary["total_demand"].sum()
        )

        # Show only the top 5 categories on the dashboard
        category_summary = (
            full_category_summary.head(5).to_dict("records")
        )

        # Read live OptiChain inventory
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                product_id,
                product_name,
                product_category,
                sku,
                quantity_available,
                reorder_level,
                unit_price
            FROM inventory
            ORDER BY product_name
        """)

        inventory = cursor.fetchall()

        # Identify inventory alerts
        inventory_alerts = []

        for product in inventory:
            quantity = product["quantity_available"] or 0
            reorder_level = product["reorder_level"] or 0

            if quantity <= reorder_level:
                inventory_alerts.append(product)

        cursor.close()

        # Prepare historical demand chart data
        demand_chart = []

        for category in categories:
            category_data = monthly_demand[
                monthly_demand["category"] == category
            ].copy()

            category_data["month"] = (
                category_data["month"].dt.strftime("%b %Y")
            )

            demand_chart.append({
                "category": category,
                "values": [
                    float(
                        category_data.loc[
                            category_data["month"] == month, "demand"
                        ].sum()
                    )
                    for month in monthly_labels
                ]
            })

        # Prepare next-month historical baseline forecast
        # Best-performing method: Previous Month

        latest_month = monthly_demand["month"].max()
        next_month = latest_month + pd.DateOffset(months=1)

        latest_demand = monthly_demand[
            monthly_demand["month"] == latest_month
        ].copy()

        next_month_forecast = []

        for _, row in latest_demand.iterrows():
            next_month_forecast.append({
                "category": row["category"],
                "previous_month_demand": float(row["demand"]),
                "forecast_demand": float(row["demand"])
            })

        forecast_source_month = latest_month.strftime("%B %Y")
        forecast_month = next_month.strftime("%B %Y")

        # Read demand forecasting evaluation results
        all_results = pd.read_csv(
            "dataset/demand_method_comparison.csv"
        )

        regular_results = pd.read_csv(
            "dataset/demand_method_comparison_regular.csv"
        )

        # Evaluate all categories
        all_evaluation = (
            all_results.groupby("method")
            .agg(
                MAE=("MAE", "mean"),
                RMSE=("RMSE", "mean")
            )
            .reset_index()
            .sort_values("MAE")
            .round(2)
            .to_dict("records")
        )

        # Evaluate regular-demand categories
        regular_evaluation = (
            regular_results.groupby("method")
            .agg(
                MAE=("MAE", "mean"),
                RMSE=("RMSE", "mean")
            )
            .reset_index()
            .sort_values("MAE")
            .round(2)
            .to_dict("records")
        )

        total_evaluated_categories = (
            all_results["category"].nunique()
        )

        regular_evaluated_categories = (
            regular_results["category"].nunique()
        )

        best_all_method = all_evaluation[0]["method"]
        best_regular_method = regular_evaluation[0]["method"]

        return render_template(
            "ai_demand_inventory.html",

            monthly_labels=monthly_labels,
            categories=categories,
            category_summary=category_summary,
            total_historical_demand=total_historical_demand,
            demand_chart=demand_chart,
            next_month_forecast=next_month_forecast,
            forecast_source_month=forecast_source_month,
            forecast_month=forecast_month,
            
            inventory=inventory,
            inventory_alerts=inventory_alerts,
            total_stock=sum(
                product["quantity_available"] or 0
                for product in inventory
            ),

            all_evaluation=all_evaluation,
            regular_evaluation=regular_evaluation,
            total_evaluated_categories=total_evaluated_categories,
            regular_evaluated_categories=regular_evaluated_categories,
            best_all_method=best_all_method,
            best_regular_method=best_regular_method
        )

    except Exception as e:
        return f"Error loading AI Demand & Inventory page: {e}"

    finally:
        if connection:
            connection.close()



# Public Demo - All Historical Category Demand
@app.route("/demo/all-category-demand")
def demo_all_category_demand():

    try:
        df = pd.read_csv("dataset/monthly_demand_data.csv")

        df["category"] = df["category"].astype(str).str.strip()
        df["month"] = pd.to_datetime(df["month"], errors="coerce")
        df["demand"] = pd.to_numeric(
            df["demand"], errors="coerce"
        ).fillna(0)

        df = df.dropna(subset=["month"])

        monthly_demand = (
            df.groupby(["month", "category"])["demand"]
            .sum()
            .reset_index()
        )

        full_category_summary = (
            monthly_demand.groupby("category")
            .agg(
                total_demand=("demand", "sum"),
                average_monthly_demand=("demand", "mean"),
                active_months=("demand", lambda x: (x > 0).sum())
            )
            .reset_index()
            .sort_values("total_demand", ascending=False)
        )

        category_summary = full_category_summary.to_dict("records")

        total_historical_demand = float(
            full_category_summary["total_demand"].sum()
        )

        return render_template(
            "all_category_demand.html",
            category_summary=category_summary,
            total_historical_demand=total_historical_demand,
            total_categories=len(category_summary),
            demo_mode=True
        )

    except Exception as e:
        return f"Error loading public category demand records: {e}"


# Public Demo - AI Demand & Inventory

@app.route("/demo/ai-demand-inventory")
def demo_ai_demand_inventory():

    connection = None
    cursor = None

    try:
        # Read prepared historical demand data
        df = pd.read_csv("dataset/monthly_demand_data.csv")

        df["category"] = df["category"].astype(str).str.strip()
        df["month"] = pd.to_datetime(df["month"], errors="coerce")
        df["demand"] = pd.to_numeric(
            df["demand"], errors="coerce"
        ).fillna(0)

        df = df.dropna(subset=["month"])

        monthly_demand = (
            df.groupby(["month", "category"])["demand"]
            .sum()
            .reset_index()
        )

        monthly_labels = (
            monthly_demand["month"]
            .drop_duplicates()
            .sort_values()
            .dt.strftime("%b %Y")
            .tolist()
        )

        categories = sorted(
            monthly_demand["category"].unique().tolist()
        )

        full_category_summary = (
            monthly_demand.groupby("category")
            .agg(
                total_demand=("demand", "sum"),
                average_monthly_demand=("demand", "mean"),
                active_months=("demand", lambda x: (x > 0).sum())
            )
            .reset_index()
            .sort_values("total_demand", ascending=False)
        )

        total_historical_demand = float(
            full_category_summary["total_demand"].sum()
        )

        category_summary = (
            full_category_summary.head(5).to_dict("records")
        )

        # Read sample inventory for public viewing only
        connection = get_db_connection()
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                product_id,
                product_name,
                product_category,
                sku,
                quantity_available,
                reorder_level,
                unit_price
            FROM inventory
            ORDER BY product_name
        """)

        inventory = cursor.fetchall()

        inventory_alerts = []

        for product in inventory:
            quantity = product["quantity_available"] or 0
            reorder_level = product["reorder_level"] or 0

            if quantity <= reorder_level:
                inventory_alerts.append(product)

        cursor.close()
        cursor = None

        demand_chart = []

        for category in categories:
            category_data = monthly_demand[
                monthly_demand["category"] == category
            ].copy()

            category_data["month"] = (
                category_data["month"].dt.strftime("%b %Y")
            )

            demand_chart.append({
                "category": category,
                "values": [
                    float(
                        category_data.loc[
                            category_data["month"] == month, "demand"
                        ].sum()
                    )
                    for month in monthly_labels
                ]
            })

        # Prepare next-month historical baseline forecast
        latest_month = monthly_demand["month"].max()
        next_month = latest_month + pd.DateOffset(months=1)

        latest_demand = monthly_demand[
            monthly_demand["month"] == latest_month
        ].copy()

        next_month_forecast = []

        for _, row in latest_demand.iterrows():
            next_month_forecast.append({
                "category": row["category"],
                "previous_month_demand": float(row["demand"]),
                "forecast_demand": float(row["demand"])
            })

        forecast_source_month = latest_month.strftime("%B %Y")
        forecast_month = next_month.strftime("%B %Y")

        # Read demand forecasting evaluation results
        all_results = pd.read_csv(
            "dataset/demand_method_comparison.csv"
        )

        regular_results = pd.read_csv(
            "dataset/demand_method_comparison_regular.csv"
        )

        all_evaluation = (
            all_results.groupby("method")
            .agg(
                MAE=("MAE", "mean"),
                RMSE=("RMSE", "mean")
            )
            .reset_index()
            .sort_values("MAE")
            .round(2)
            .to_dict("records")
        )

        regular_evaluation = (
            regular_results.groupby("method")
            .agg(
                MAE=("MAE", "mean"),
                RMSE=("RMSE", "mean")
            )
            .reset_index()
            .sort_values("MAE")
            .round(2)
            .to_dict("records")
        )

        total_evaluated_categories = (
            all_results["category"].nunique()
        )

        regular_evaluated_categories = (
            regular_results["category"].nunique()
        )

        best_all_method = all_evaluation[0]["method"]
        best_regular_method = regular_evaluation[0]["method"]

        return render_template(
            "ai_demand_inventory.html",
            monthly_labels=monthly_labels,
            categories=categories,
            category_summary=category_summary,
            total_historical_demand=total_historical_demand,
            demand_chart=demand_chart,
            next_month_forecast=next_month_forecast,
            forecast_source_month=forecast_source_month,
            forecast_month=forecast_month,
            inventory=inventory,
            inventory_alerts=inventory_alerts,
            total_stock=sum(
                product["quantity_available"] or 0
                for product in inventory
            ),
            all_evaluation=all_evaluation,
            regular_evaluation=regular_evaluation,
            total_evaluated_categories=total_evaluated_categories,
            regular_evaluated_categories=regular_evaluated_categories,
            best_all_method=best_all_method,
            best_regular_method=best_regular_method,
            demo_mode=True
        )

    except Exception as e:
        return f"Error loading public AI Demand & Inventory page: {e}"

    finally:
        if cursor:
            cursor.close()
        if connection:
            connection.close()


# User Management - Administrator Only
@app.route("/user_management", methods=["GET", "POST"])
@role_required("Administrator")
def user_management():

    roles = [
        "Administrator",
        "Procurement Manager",
        "Logistics Manager",
        "Management"
    ]

    connection = get_db_connection()
    cursor = connection.cursor()

    try:
        if request.method == "POST":

            username = request.form.get("username", "").strip()
            password = request.form.get("password", "")
            role = request.form.get("role", "")

            if not username or not password or not role:
                flash("Please complete all fields.", "danger")

            elif len(username) > 50:
                flash("Username cannot exceed 50 characters.", "danger")

            elif len(password) < 8:
                flash("Password must contain at least 8 characters.", "danger")

            elif role not in roles:
                flash("Please select a valid role.", "danger")

            else:
                cursor.execute(
                    "SELECT user_id FROM users WHERE username = %s",
                    (username,)
                )

                existing_user = cursor.fetchone()

                if existing_user:
                    flash("This username already exists.", "danger")

                else:
                    password_hash = generate_password_hash(password)

                    cursor.execute("""
                        INSERT INTO users
                        (username, password_hash, role, is_active)
                        VALUES (%s, %s, %s, TRUE)
                    """, (username, password_hash, role))

                    connection.commit()
                    flash("User account created successfully.", "success")

            return redirect(url_for("user_management"))

        cursor.execute("""
            SELECT user_id, username, role, created_at, is_active
            FROM users
            ORDER BY user_id DESC
        """)

        users = cursor.fetchall()

        return render_template(
            "user_management.html",
            users=users,
            roles=roles
        )

    finally:
        cursor.close()
        connection.close()
# Run Flask
if __name__ == "__main__":
    app.run(debug=True)