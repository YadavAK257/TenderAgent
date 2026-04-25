import pandas as pd
from pymongo import MongoClient
import os
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# MongoDB connection
MONGODB_URI = os.getenv('MONGODB_URI')

def import_vendors_from_excel():
    """Import vendor data from Excel file to MongoDB Atlas"""
    
    # Read Excel file
    excel_path = r'C:\Users\aksha\Projects\Tender Data\Vendor List.xlsx'
    df = pd.read_excel(excel_path, header=2)
    
    # Rename columns
    df.columns = ['Col1', 'SrNo', 'MakeBrand', 'ProductType', 'VendorName', 'Email']
    
    # Filter out header row and empty rows
    df = df[df['SrNo'].notna() & (df['SrNo'] != 'Sr No.')]
    df = df[df['MakeBrand'].notna() & (df['MakeBrand'] != 'Make Brand')]
    
    # Clean email addresses - extract from strings like "Name <email>"
    def clean_email(email_str):
        if pd.isna(email_str):
            return None
        email_str = str(email_str)
        # Extract email from "Name <email>" format
        if '<' in email_str and '>' in email_str:
            start = email_str.find('<') + 1
            end = email_str.find('>')
            return email_str[start:end].strip()
        # Handle comma-separated emails
        if ',' in email_str:
            emails = [e.strip() for e in email_str.split(',')]
            return emails[0]  # Return first email
        return email_str.strip()
    
    # Clean vendor names - remove quotes and extra text
    def clean_vendor_name(name_str):
        if pd.isna(name_str):
            return None
        name_str = str(name_str)
        # Remove quotes
        name_str = name_str.replace("'", "").replace('"', '')
        # Remove email if present in name
        if '<' in name_str:
            name_str = name_str.split('<')[0].strip()
        return name_str.strip()
    
    # Connect to MongoDB
    client = MongoClient(MONGODB_URI)
    db = client['tenderai']
    vendors_collection = db['vendors']
    
    # Clear existing vendors (optional - comment out if you want to keep existing data)
    print("Clearing existing vendors...")
    vendors_collection.delete_many({})
    
    # Group vendors by make and email to handle multiple product types
    vendor_dict = {}
    for _, row in df.iterrows():
        make = row['MakeBrand']
        product_type = row['ProductType']
        vendor_name = clean_vendor_name(row['VendorName'])
        email = clean_email(row['Email'])
        
        # Skip if essential fields are missing
        if not make or not product_type or not vendor_name or not email:
            print(f"Skipping row with missing data: {row.to_dict()}")
            continue
        
        # Create unique key
        key = (make, email)
        
        if key not in vendor_dict:
            vendor_dict[key] = {
                'make': make,
                'productTypes': [product_type],
                'vendorName': vendor_name,
                'email': email,
                'addedDate': pd.Timestamp.now()
            }
        else:
            # Add product type if not already present
            if product_type not in vendor_dict[key]['productTypes']:
                vendor_dict[key]['productTypes'].append(product_type)
    
    # Convert to list for insertion
    vendors_to_insert = list(vendor_dict.values())
    
    # Bulk insert
    if vendors_to_insert:
        result = vendors_collection.insert_many(vendors_to_insert)
        print(f"Successfully inserted {len(result.inserted_ids)} vendors")
    else:
        print("No vendors to insert")
    
    # Display summary
    print(f"\nSummary:")
    print(f"Total rows in Excel: {len(df)}")
    print(f"Vendors inserted: {len(vendors_to_insert)}")
    print(f"\nUnique Product Types: {df['ProductType'].unique()}")
    print(f"\nUnique Makes: {df['MakeBrand'].unique()}")
    
    client.close()

if __name__ == '__main__':
    import_vendors_from_excel()
