from apify import Actor
from playwright.sync_api import sync_playwright
from bs4 import BeautifulSoup
import re
import json
from datetime import datetime
from pymongo import MongoClient


async def main():
    async with Actor:

        # 1️⃣ Read input from Apify
        input_data = await Actor.get_input() or {}

        start_url = input_data.get("startUrl")
        mongo_uri = input_data.get("mongoUri")
        database_name = input_data.get("databaseName")
        collection_name = input_data.get("collectionName")

        proxy_settings = input_data.get("proxy", {
            "useApifyProxy": True,
            "apifyProxyGroups": ["RESIDENTIAL"]
        })

        # 2️⃣ Connect to MongoDB
        mongo_client = MongoClient(mongo_uri)
        db = mongo_client[database_name]
        collection = db[collection_name]

        scraped_items = []

        # 3️⃣ Start Playwright with Proxy
        proxy_config = Actor.create_proxy_configuration(proxy_settings)

        with sync_playwright() as p:
            browser = p.chromium.launch(
                headless=True,
                proxy={"server": proxy_config.new_url()}
            )
            page = browser.new_page()

            # ----------------------
            # 4️⃣ Load MAIN LIST PAGE
            # ----------------------
            page.goto(start_url, timeout=60000)
            page.wait_for_timeout(3000)

            list_html = page.content()
            soup = BeautifulSoup(list_html, "html.parser")

            jobs_data = soup.find_all("div", class_="product-wrapper card-body")

            for job in jobs_data:

                title = job.find("a").text.strip()
                price = job.find("h4").text.strip()
                rating = len(job.find("div", class_="ratings").find_all("span", class_="ws-icon-star"))
                reviews_count = job.find("p", class_="review-count float-end").text.strip()

                base_url = start_url.split("/")[0] + "//" + start_url.split("/")[2]
                product_url = base_url + job.find("a")["href"]

                # ------------------------------
                # 5️⃣ OPEN PRODUCT PAGE
                # ------------------------------
                page.goto(product_url, timeout=60000)
                page.wait_for_timeout(2000)

                product_html = page.content()
                desc_soup = BeautifulSoup(product_html, "html.parser")

                desc_element = desc_soup.find("div", class_="product-wrapper card-body")
                if desc_element:
                    description = re.sub(r'\s+', ' ', desc_element.text.strip())
                else:
                    description = ""

                item = {
                    "title": title,
                    "price": price,
                    "rating": rating,
                    "reviews_count": reviews_count,
                    "product_url": product_url,
                    "description": description,
                    "scraped_at": datetime.now().isoformat()
                }

                scraped_items.append(item)

                # Save to Apify dataset
                await Actor.push_data(item)

                # Save to MongoDB
                collection.insert_one(item)

            browser.close()

        # ----------------------------------------
        # 6️⃣ SAVE JSON FILE WITH DATE IN KV STORE
        # ----------------------------------------
        today = datetime.now().strftime("%Y-%m-%d")
        file_name = f"products-{today}.json"

        await Actor.set_value(
            file_name,
            json.dumps(scraped_items, ensure_ascii=False, indent=4),
            content_type="application/json"
        )

        print("\n🎉 SCRAPING COMPLETE!")
        print("📁 JSON Saved:", file_name)
        print("🗂 MongoDB Records Inserted:", len(scraped_items))
