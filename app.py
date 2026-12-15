
import streamlit as st
import sqlite3
import json
import time
from datetime import date
from urllib.parse import quote_plus

import pandas as pd
import requests
from bs4 import BeautifulSoup
from ddgs import DDGS


DB = "master_cookbook.db"

st.set_page_config(
    page_title="Kitchen Management System",
    page_icon="🍳",
    layout="wide"
)


# ---------- DATABASE ----------

def db():
    return sqlite3.connect(DB, check_same_thread=False)


def setup_database():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS recipes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE,
                url TEXT,
                description TEXT,
                ingredients TEXT,
                instructions TEXT,
                prep_time TEXT,
                cook_time TEXT,
                servings TEXT,
                category TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS inventory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT,
                name TEXT NOT NULL,
                category TEXT,
                supplier TEXT,
                unit TEXT,
                cost REAL DEFAULT 0,
                quantity REAL DEFAULT 0,
                par REAL DEFAULT 0
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS waste (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT,
                item TEXT,
                quantity REAL,
                unit TEXT,
                reason TEXT,
                cost REAL
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS movements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT,
                item TEXT,
                movement TEXT,
                quantity REAL,
                note TEXT
            )
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                order_date TEXT,
                supplier TEXT,
                item TEXT,
                quantity REAL,
                unit TEXT,
                status TEXT DEFAULT 'Needed',
                note TEXT
            )
        """)


def read_df(query, params=()):
    with db() as conn:
        return pd.read_sql_query(query, conn, params=params)


def recipe_rows(term=""):
    with db() as conn:
        if term:
            return conn.execute(
                """
                SELECT * FROM recipes
                WHERE name LIKE ?
                OR ingredients LIKE ?
                OR category LIKE ?
                ORDER BY name
                """,
                (f"%{term}%",) * 3
            ).fetchall()

        return conn.execute(
            "SELECT * FROM recipes ORDER BY name"
        ).fetchall()


def add_recipe(data):
    with db() as conn:
        conn.execute("""
            INSERT OR REPLACE INTO recipes
            (
                name, url, description, ingredients,
                instructions, prep_time, cook_time,
                servings, category
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, tuple(data))


# ---------- RECIPE DISCOVERY ----------

def find_recipe(data):
    if isinstance(data, list):
        for item in data:
            found = find_recipe(item)
            if found:
                return found

    if isinstance(data, dict):
        types = data.get("@type", [])

        if isinstance(types, str):
            types = [types]

        normalized_types = [
            str(x).split("/")[-1].split("#")[-1]
            for x in types
        ]

        if "Recipe" in normalized_types:
            return data

        for value in data.values():
            found = find_recipe(value)
            if found:
                return found

    return None


def instructions_text(data):
    if isinstance(data, str):
        return data

    if isinstance(data, list):
        return "\n".join(
            filter(None, (instructions_text(x) for x in data))
        )

    if isinstance(data, dict):
        if "text" in data:
            return str(data["text"])

        if "itemListElement" in data:
            return instructions_text(data["itemListElement"])

        if "name" in data:
            return str(data["name"])

    return ""


def extract_recipe(url, category):
    try:
        response = requests.get(
            url,
            headers={"User-Agent": "Mozilla/5.0"},
            timeout=15
        )
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        for script in soup.find_all(
            "script",
            type="application/ld+json"
        ):
            try:
                raw = json.loads(
                    script.string or script.get_text()
                )

                item = find_recipe(raw)

                if item:
                    ingredients = item.get("recipeIngredient", [])

                    if not isinstance(ingredients, list):
                        ingredients = [str(ingredients)]

                    return (
                        item.get("name", "Untitled recipe"),
                        url,
                        item.get("description", ""),
                        "\n".join(map(str, ingredients)),
                        instructions_text(
                            item.get("recipeInstructions", [])
                        ),
                        item.get("prepTime", ""),
                        item.get("cookTime", ""),
                        str(item.get("recipeYield", "")),
                        category
                    )

            except (ValueError, TypeError):
                pass

    except requests.RequestException:
        pass

    return None


def collect_recipes(term, category, limit):
    count = 0

    with DDGS() as search:
        results = list(
            search.text(
                f"{term} recipe ingredients instructions",
                max_results=limit
            )
        )

    for result in results:
        url = result.get("href")

        if not url:
            continue

        item = extract_recipe(url, category)

        if item:
            with db() as conn:
                before = conn.total_changes

                conn.execute("""
                    INSERT OR IGNORE INTO recipes
                    (
                        name, url, description, ingredients,
                        instructions, prep_time, cook_time,
                        servings, category
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, item)

                count += conn.total_changes - before

        time.sleep(0.3)

    return count


# ---------- START APP ----------

setup_database()

st.title("🍳 Kitchen Management System")
st.caption(
    "Recipes • Inventory • Ordering • Waste • Food Cost"
)

tabs = st.tabs([
    "📚 Master Cookbook",
    "📦 Inventory",
    "🧾 Orders",
    "🗑️ Waste",
    "📋 Inventory Sheet",
    "💲 Food Cost"
])


# ==================================================
# MASTER COOKBOOK
# ==================================================

with tabs[0]:

    recipe_tabs = st.tabs([
        "🔎 Find Recipes",
        "📚 My Cookbook",
        "📥 Collect Recipes"
    ])

    # ---------- FIND RECIPES ----------

    with recipe_tabs[0]:

        st.header("🔎 Ingredient Search")

        if "find_ingredients" not in st.session_state:
            st.session_state.find_ingredients = [""]

        for i in range(len(st.session_state.find_ingredients)):

            c1, c2 = st.columns([12, 1])

            st.session_state.find_ingredients[i] = (
                c1.text_input(
                    "Ingredient",
                    value=st.session_state.find_ingredients[i],
                    key=f"find_ing_{i}",
                    label_visibility="collapsed",
                    placeholder="Example: Chicken breast"
                )
            )

            if c2.button("✕", key=f"find_del_{i}"):
                st.session_state.find_ingredients.pop(i)
                st.rerun()

        a, b = st.columns([2, 8])

        if a.button("＋ Add Ingredient"):
            st.session_state.find_ingredients.append("")
            st.rerun()

        terms = [
            x.strip()
            for x in st.session_state.find_ingredients
            if x.strip()
        ]

        if terms:

            query = quote_plus(" ".join(terms))

            st.subheader("Search Cooking Websites")

            sites = {
                "AllRecipes":
                    "https://www.allrecipes.com/search?q=",

                "Serious Eats":
                    "https://www.seriouseats.com/search?q=",

                "Epicurious":
                    "https://www.epicurious.com/search?q=",

                "Simply Recipes":
                    "https://www.simplyrecipes.com/search?q=",

                "Budget Bytes":
                    "https://www.budgetbytes.com/?s=",

                "BBC Good Food":
                    "https://www.bbcgoodfood.com/search?q="
            }

            cols = st.columns(3)

            for i, (name, url) in enumerate(sites.items()):
                cols[i % 3].markdown(
                    f"[🍽️ {name}]({url}{query})"
                )

        else:
            st.info(
                "Add ingredients above to start finding recipes."
            )


    # ---------- MY COOKBOOK ----------

    with recipe_tabs[1]:

        st.header("📚 My Cookbook")

        # Manual recipe entry

        with st.expander("＋ Add a Recipe Manually"):

            with st.form(
                "add_recipe_form",
                clear_on_submit=True
            ):

                name = st.text_input("Recipe name")

                category = st.selectbox(
                    "Category",
                    [
                        "Dinner",
                        "Breakfast",
                        "Lunch",
                        "Dessert",
                        "Appetizer",
                        "Baking",
                        "Side Dish",
                        "Other"
                    ],
                    key="manual_recipe_category"
                )

                description = st.text_input(
                    "Short description"
                )

                c1, c2, c3 = st.columns(3)

                prep = c1.text_input("Prep time")
                cook = c2.text_input("Cook time")
                servings = c3.text_input("Servings")

                source = st.text_input(
                    "Source URL (optional)"
                )

                st.markdown("**Ingredients** (one per line)")

                ingredients = st.text_area(
                    "Ingredients",
                    placeholder=(
                        "1 lb chicken breast\n"
                        "2 tbsp olive oil\n"
                        "1 tsp garlic"
                    ),
                    height=150,
                    label_visibility="collapsed"
                )

                directions = st.text_area(
                    "Instructions",
                    height=220
                )

                save = st.form_submit_button(
                    "Save Recipe"
                )

            if save:

                if not name.strip():
                    st.error("Please enter a recipe name.")

                else:

                    add_recipe((
                        name.strip(),
                        source.strip(),
                        description,
                        ingredients,
                        directions,
                        prep,
                        cook,
                        servings,
                        category
                    ))

                    st.success(
                        f"Saved {name} to My Cookbook."
                    )

        st.divider()

        term = st.text_input(
            "Search saved recipes",
            placeholder=(
                "Search by recipe, ingredient or category..."
            ),
            key="cookbook_search"
        )

        recipes = recipe_rows(term)

        st.write(
            f"Recipes found: **{len(recipes)}**"
        )

        if not recipes:

            st.info(
                "Your cookbook is empty. "
                "Add a recipe manually or use Collect Recipes."
            )

        for r in recipes:

            with st.expander(f"🍽️ {r[1]}"):

                st.write(
                    r[3] or "No description available."
                )

                st.markdown("**Ingredients**")

                for line in (r[4] or "").splitlines():
                    st.markdown(f"- {line}")

                st.markdown("**Instructions**")

                st.write(
                    r[5] or "No instructions available."
                )

                x, y, z = st.columns(3)

                x.caption(f"Prep: {r[6] or 'Unknown'}")
                y.caption(f"Cook: {r[7] or 'Unknown'}")
                z.caption(f"Servings: {r[8] or 'Unknown'}")

                st.caption(
                    f"Category: {r[9] or 'Uncategorized'}"
                )

                if r[2]:
                    st.markdown(
                        f"[View Original Recipe]({r[2]})"
                    )

                if st.button(
                    "Delete Recipe",
                    key=f"recipe_delete_{r[0]}"
                ):

                    with db() as conn:
                        conn.execute(
                            "DELETE FROM recipes WHERE id = ?",
                            (r[0],)
                        )

                    st.rerun()


    # ---------- COLLECT RECIPES ----------

    with recipe_tabs[2]:

        st.header("📥 Collect Recipes")

        st.write(
            "Search the web for recipes and import "
            "supported recipes directly into your cookbook."
        )

        with st.form("collect_form"):

            search_term = st.text_input(
                "What recipes are you looking for?",
                placeholder="Example: Creamy chicken pasta"
            )

            category = st.selectbox(
                "Recipe Category",
                [
                    "Dinner",
                    "Breakfast",
                    "Lunch",
                    "Dessert",
                    "Appetizer",
                    "Baking",
                    "Side Dish",
                    "Other"
                ],
                key="collect_recipe_category"
            )

            limit = st.slider(
                "Maximum websites to check",
                5,
                20,
                10
            )

            go = st.form_submit_button(
                "🔍 Search and Import Recipes"
            )

        if go:

            if not search_term.strip():

                st.warning("Enter a recipe search first.")

            else:

                with st.spinner(
                    "Searching for recipes..."
                ):

                    try:

                        saved = collect_recipes(
                            search_term,
                            category,
                            limit
                        )

                        st.success(
                            f"Finished! Saved {saved} new recipes."
                        )

                    except Exception as e:

                        st.error(
                            f"Search failed: {e}"
                        )


# ==================================================
# INVENTORY
# ==================================================

with tabs[1]:

    st.header("📦 Inventory")

    with st.form(
        "inventory_add",
        clear_on_submit=True
    ):

        st.subheader("Add inventory item")

        c = st.columns(4)

        sku = c[0].text_input("SKU")
        item = c[1].text_input("Item name")
        cat = c[2].text_input("Category")
        supplier = c[3].text_input("Supplier")

        c = st.columns(4)

        unit = c[0].text_input(
            "Unit",
            placeholder="lb, case, each"
        )

        cost = c[1].number_input(
            "Unit cost ($)",
            min_value=0.0,
            step=0.01
        )

        qty = c[2].number_input(
            "Quantity on hand",
            min_value=0.0,
            step=1.0
        )

        par = c[3].number_input(
            "Par level",
            min_value=0.0,
            step=1.0
        )

        if st.form_submit_button("Add Item"):

            if item.strip():

                with db() as conn:

                    conn.execute("""
                        INSERT INTO inventory
                        (
                            sku, name, category, supplier,
                            unit, cost, quantity, par
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        sku,
                        item,
                        cat,
                        supplier,
                        unit,
                        cost,
                        qty,
                        par
                    ))

                st.success("Inventory item added.")
                st.rerun()

            else:

                st.error("Item name is required.")

    inv = read_df(
        "SELECT * FROM inventory ORDER BY name"
    )

    if not inv.empty:

        st.subheader("Current Stock")

        st.dataframe(
            inv,
            use_container_width=True,
            hide_index=True
        )

        low = inv[inv.quantity < inv.par]

        if not low.empty:

            st.warning(
                "Below par: "
                + ", ".join(low.name.astype(str).tolist())
            )

        selected = st.selectbox(
            "Select item to adjust or delete",
            inv.id.tolist(),
            format_func=lambda x: inv.loc[
                inv.id == x, "name"
            ].iloc[0]
        )

        row = inv[inv.id == selected].iloc[0]

        c1, c2 = st.columns(2)

        newqty = c1.number_input(
            "Set quantity on hand",
            min_value=0.0,
            value=float(row.quantity),
            key=f"adjust_qty_{selected}"
        )

        if c1.button("Update Quantity"):

            with db() as conn:

                conn.execute(
                    "UPDATE inventory SET quantity = ? WHERE id = ?",
                    (newqty, int(selected))
                )

                conn.execute("""
                    INSERT INTO movements
                    (date, item, movement, quantity, note)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    str(date.today()),
                    row["name"],
                    "Adjustment",
                    newqty - float(row.quantity),
                    "Manual stock update"
                ))

            st.success("Quantity updated.")
            st.rerun()

        if c2.button("Delete Inventory Item"):

            with db() as conn:

                conn.execute(
                    "DELETE FROM inventory WHERE id = ?",
                    (int(selected),)
                )

            st.rerun()

    else:

        st.info(
            "No inventory items yet. Add your first item above."
        )


# ==================================================
# ORDERS
# ==================================================

with tabs[2]:

    st.header("🧾 Orders")

    with st.form(
        "order_add",
        clear_on_submit=True
    ):

        c = st.columns(3)

        supplier = c[0].text_input("Supplier")
        item = c[1].text_input("Item to order")

        qty = c[2].number_input(
            "Quantity",
            min_value=0.0,
            step=1.0
        )

        c = st.columns(3)

        unit = c[0].text_input(
            "Unit",
            placeholder="case, lb, each"
        )

        order_date = c[1].date_input(
            "Order date",
            value=date.today()
        )

        status = c[2].selectbox(
            "Status",
            ["Needed", "Ordered", "Received"]
        )

        note = st.text_input("Notes")

        if st.form_submit_button("Add to Orders"):

            if item.strip():

                with db() as conn:

                    conn.execute("""
                        INSERT INTO orders
                        (
                            order_date, supplier, item,
                            quantity, unit, status, note
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                    """, (
                        str(order_date),
                        supplier,
                        item,
                        qty,
                        unit,
                        status,
                        note
                    ))

                st.success("Order added.")
                st.rerun()

            else:

                st.error("Enter an item.")

    orders = read_df(
        """
        SELECT * FROM orders
        ORDER BY order_date DESC, id DESC
        """
    )

    if not orders.empty:

        st.dataframe(
            orders,
            use_container_width=True,
            hide_index=True
        )

        oid = st.selectbox(
            "Order to update/delete",
            orders.id.tolist(),
            format_func=lambda x: orders.loc[
                orders.id == x, "item"
            ].iloc[0]
        )

        c1, c2 = st.columns(2)

        newstatus = c1.selectbox(
            "Update status",
            ["Needed", "Ordered", "Received"],
            key=f"order_status_{oid}"
        )

        if c1.button("Update Order Status"):

            with db() as conn:

                conn.execute(
                    "UPDATE orders SET status = ? WHERE id = ?",
                    (newstatus, int(oid))
                )

            st.rerun()

        if c2.button("Delete Order"):

            with db() as conn:

                conn.execute(
                    "DELETE FROM orders WHERE id = ?",
                    (int(oid),)
                )

            st.rerun()

    else:

        st.info("No orders yet.")


# ==================================================
# WASTE
# ==================================================

with tabs[3]:

    st.header("🗑️ Waste Log")

    with st.form(
        "waste_add",
        clear_on_submit=True
    ):

        c = st.columns(3)

        item = c[0].text_input("Wasted item")

        qty = c[1].number_input(
            "Quantity",
            min_value=0.0,
            step=1.0
        )

        unit = c[2].text_input("Unit")

        c = st.columns(3)

        waste_date = c[0].date_input(
            "Date",
            value=date.today()
        )

        reason = c[1].selectbox(
            "Reason",
            [
                "Spoilage",
                "Overproduction",
                "Prep waste",
                "Damaged",
                "Returned",
                "Other"
            ]
        )

        cost = c[2].number_input(
            "Estimated cost ($)",
            min_value=0.0,
            step=0.01
        )

        if st.form_submit_button("Log Waste"):

            if item.strip():

                with db() as conn:

                    conn.execute("""
                        INSERT INTO waste
                        (date, item, quantity, unit, reason, cost)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (
                        str(waste_date),
                        item,
                        qty,
                        unit,
                        reason,
                        cost
                    ))

                st.success("Waste recorded.")
                st.rerun()

            else:

                st.error("Enter an item.")

    waste = read_df(
        "SELECT * FROM waste ORDER BY date DESC, id DESC"
    )

    if not waste.empty:

        st.metric(
            "Total recorded waste cost",
            f"${waste.cost.sum():,.2f}"
        )

        st.dataframe(
            waste,
            use_container_width=True,
            hide_index=True
        )

    else:

        st.info("No waste recorded yet.")


# ==================================================
# INVENTORY SHEET
# ==================================================

with tabs[4]:

    st.header("📋 Inventory Sheet")

    inv = read_df("""
        SELECT
            sku,
            name,
            category,
            supplier,
            unit,
            cost,
            quantity,
            par
        FROM inventory
        ORDER BY category, name
    """)

    if inv.empty:

        st.info(
            "Add items in Inventory to build your inventory sheet."
        )

    else:

        st.dataframe(
            inv,
            use_container_width=True,
            hide_index=True
        )

        st.download_button(
            "Download Inventory Sheet (CSV)",
            inv.to_csv(index=False).encode("utf-8"),
            "inventory_sheet.csv",
            "text/csv"
        )


# ==================================================
# FOOD COST
# ==================================================

with tabs[5]:

    st.header("💲 Food Cost Calculator")

    st.caption(
        "Estimate a plate's ingredient cost and food-cost percentage."
    )

    with st.form("food_cost_form"):

        menu_price = st.number_input(
            "Menu selling price ($)",
            min_value=0.0,
            step=0.25
        )

        ingredient_cost = st.number_input(
            "Total ingredient cost per serving ($)",
            min_value=0.0,
            step=0.05
        )

        submitted = st.form_submit_button(
            "Calculate Food Cost"
        )

    if submitted:

        if menu_price > 0:

            pct = ingredient_cost / menu_price * 100

            c1, c2 = st.columns(2)

            c1.metric(
                "Cost per serving",
                f"${ingredient_cost:,.2f}"
            )

            c2.metric(
                "Food cost percentage",
                f"{pct:.1f}%"
            )

            st.write(
                "Gross profit before other expenses: "
                f"**${menu_price - ingredient_cost:,.2f}** per serving."
            )

        else:

            st.warning(
                "Enter a menu selling price greater than zero."
            )


# ---------- FOOTER ----------

st.divider()

st.caption(
    "Kitchen Management System | "
    "Recipes • Inventory • Ordering • Waste • Food Cost"
)
