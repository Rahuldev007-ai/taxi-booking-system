from datetime import timedelta
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.utils import timezone
from admin_users.models import User, Driver, Taxi, Booking
from core.models import AdminUser


class Command(BaseCommand):
    help = "Populate the database with realistic seed data for CabZy Taxi Booking System."

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Clear existing seeded demo records before recreating them.",
        )

    def handle(self, *args, **options):
        if options["reset"]:
            Booking.objects.all().delete()
            Taxi.objects.all().delete()
            Driver.objects.all().delete()
            User.objects.all().delete()
            self.stdout.write(self.style.WARNING("Cleared existing bookings, taxis, drivers, and users."))

        # 1. Admin User
        admin_obj, admin_created = AdminUser.objects.get_or_create(
            username="admin",
            defaults={
                "full_name": "CabZy Dispatcher",
                "email": "admin@cabzy.in",
                "phone": "9876500000",
                "role": "SUPER_ADMIN",
                "is_active": True,
            },
        )
        if admin_created:
            admin_obj.set_password("admin123")
            admin_obj.save()

        # 2. Riders (Users)
        users_seed = [
            {"name": "Aarav Patel", "email": "aarav.patel@example.com", "mobile": "9876543210"},
            {"name": "Priya Sharma", "email": "priya.sharma@example.com", "mobile": "9876543211"},
            {"name": "Rohan Desai", "email": "rohan.desai@example.com", "mobile": "9876543212"},
            {"name": "Sneha Mehta", "email": "sneha.mehta@example.com", "mobile": "9876543213"},
            {"name": "Vikram Joshi", "email": "vikram.joshi@example.com", "mobile": "9876543214"},
        ]
        users = []
        for u_data in users_seed:
            u, created = User.objects.get_or_create(
                email=u_data["email"],
                defaults={
                    "name": u_data["name"],
                    "mobile": u_data["mobile"],
                    "is_active": True,
                },
            )
            if created:
                u.set_password("rider123")
                u.save()
            users.append(u)

        # 3. Drivers
        drivers_seed = [
            {
                "name": "Rajesh Kumar",
                "email": "rajesh.driver@cabzy.in",
                "license_number": "GJ01-2022-001122",
                "mobile": "9825011101",
                "vehicle_name": "Toyota Camry Hybrid",
                "taxi_number": "GJ-01-CZ-1001",
                "status": "AVAILABLE",
            },
            {
                "name": "Suresh Solanki",
                "email": "suresh.driver@cabzy.in",
                "license_number": "GJ01-2021-003344",
                "mobile": "9825011102",
                "vehicle_name": "Maruti Suzuki Ertiga",
                "taxi_number": "GJ-01-CZ-1002",
                "status": "ON_TRIP",
            },
            {
                "name": "Mahesh Parmar",
                "email": "mahesh.driver@cabzy.in",
                "license_number": "MH01-2020-005566",
                "mobile": "9825011103",
                "vehicle_name": "Honda City ZX",
                "taxi_number": "MH-01-CZ-2001",
                "status": "AVAILABLE",
            },
            {
                "name": "Karan Gohil",
                "email": "karan.driver@cabzy.in",
                "license_number": "MH02-2023-007788",
                "mobile": "9825011104",
                "vehicle_name": "Toyota Innova Hycross",
                "taxi_number": "MH-02-CZ-2002",
                "status": "AVAILABLE",
            },
            {
                "name": "Deepak Chauhan",
                "email": "deepak.driver@cabzy.in",
                "license_number": "GJ03-2019-009900",
                "mobile": "9825011105",
                "vehicle_name": "Hyundai i20 Asta",
                "taxi_number": "GJ-03-CZ-3001",
                "status": "OFFLINE",
            },
            {
                "name": "Amit Rathod",
                "email": "amit.driver@cabzy.in",
                "license_number": "MH04-2022-004455",
                "mobile": "9825011106",
                "vehicle_name": "Skoda Superb",
                "taxi_number": "MH-04-CZ-4001",
                "status": "AVAILABLE",
            },
        ]
        drivers = []
        for d_data in drivers_seed:
            d, created = Driver.objects.get_or_create(
                email=d_data["email"],
                defaults={
                    "name": d_data["name"],
                    "license_number": d_data["license_number"],
                    "mobile": d_data["mobile"],
                    "vehicle_name": d_data["vehicle_name"],
                    "taxi_number": d_data["taxi_number"],
                    "status": d_data["status"],
                    "is_active": True,
                },
            )
            if created:
                d.set_password("driver123")
                d.save()
            drivers.append(d)

        # 4. Taxis
        taxis_seed = [
            {
                "number": "GJ-01-CZ-1001",
                "type": "PREMIUM",
                "source": "Thaltej, Ahmedabad",
                "destination": "Navrangpura, Ahmedabad",
                "price": Decimal("240.00"),
                "availability": True,
                "driver": drivers[0],
            },
            {
                "number": "GJ-01-CZ-1002",
                "type": "SUV",
                "source": "SG Highway, Ahmedabad",
                "destination": "Sardar Vallabhbhai Patel Airport",
                "price": Decimal("480.00"),
                "availability": True,
                "driver": drivers[1],
            },
            {
                "number": "MH-01-CZ-2001",
                "type": "SEDAN",
                "source": "Bandra Station, Mumbai",
                "destination": "BKC, Mumbai",
                "price": Decimal("190.00"),
                "availability": True,
                "driver": drivers[2],
            },
            {
                "number": "MH-02-CZ-2002",
                "type": "SUV",
                "source": "Chhatrapati Shivaji Maharaj Airport",
                "destination": "Marine Drive, Mumbai",
                "price": Decimal("620.00"),
                "availability": True,
                "driver": drivers[3],
            },
            {
                "number": "GJ-03-CZ-3001",
                "type": "HATCHBACK",
                "source": "Satellite, Ahmedabad",
                "destination": "Maninagar, Ahmedabad",
                "price": Decimal("160.00"),
                "availability": False,
                "driver": drivers[4],
            },
            {
                "number": "MH-04-CZ-4001",
                "type": "PREMIUM",
                "source": "CST Terminus, Mumbai",
                "destination": "Worli Sea Face, Mumbai",
                "price": Decimal("350.00"),
                "availability": True,
                "driver": drivers[5],
            },
        ]
        taxis = []
        for t_data in taxis_seed:
            t, _ = Taxi.objects.get_or_create(
                number=t_data["number"],
                defaults=t_data,
            )
            taxis.append(t)

        # 5. Bookings & Payment Transactions (spanning all lifecycle statuses)
        now = timezone.now()
        bookings_seed = [
            {
                "user": users[0],
                "taxi": taxis[0],
                "date": now - timedelta(days=3, hours=4),
                "status": "Completed",
                "otp": "4821",
                "pickup_location": "Thaltej Cross Road, Ahmedabad",
                "drop_location": "Navrangpura, Ahmedabad",
                "distance_km": Decimal("7.40"),
                "fare_amount": Decimal("240.00"),
                "payment_method": "Online Payment (Razorpay - Demo)",
                "payment_status": "Paid",
                "payment_id": "pay_demo_seed_001",
            },
            {
                "user": users[1],
                "taxi": taxis[2],
                "date": now - timedelta(days=2, hours=6),
                "status": "Completed",
                "otp": "7392",
                "pickup_location": "Bandra West, Mumbai",
                "drop_location": "BKC, Mumbai",
                "distance_km": Decimal("5.80"),
                "fare_amount": Decimal("190.00"),
                "payment_method": "Cash on Delivery",
                "payment_status": "Paid",
                "payment_id": "COD-SEED-002",
            },
            {
                "user": users[2],
                "taxi": taxis[3],
                "date": now - timedelta(days=1, hours=9),
                "status": "Completed",
                "otp": "5194",
                "pickup_location": "Mumbai Airport T2",
                "drop_location": "Marine Drive, Mumbai",
                "distance_km": Decimal("21.50"),
                "fare_amount": Decimal("620.00"),
                "payment_method": "Online Payment (Razorpay - Demo)",
                "payment_status": "Paid",
                "payment_id": "pay_demo_seed_003",
            },
            {
                "user": users[3],
                "taxi": taxis[4],
                "date": now - timedelta(days=1, hours=2),
                "status": "Rejected",
                "otp": "6042",
                "pickup_location": "Satellite, Ahmedabad",
                "drop_location": "Maninagar, Ahmedabad",
                "distance_km": Decimal("10.20"),
                "fare_amount": Decimal("160.00"),
                "payment_method": "Pending",
                "payment_status": "Cancelled",
                "payment_id": "",
            },
            {
                "user": users[4],
                "taxi": taxis[1],
                "date": now - timedelta(hours=8),
                "status": "Dropped Off",
                "otp": "8123",
                "pickup_location": "SG Highway, Ahmedabad",
                "drop_location": "Ahmedabad Airport",
                "distance_km": Decimal("16.80"),
                "fare_amount": Decimal("480.00"),
                "payment_method": "Pending",
                "payment_status": "Pending",
                "payment_id": "",
            },
            {
                "user": users[0],
                "taxi": taxis[5],
                "date": now - timedelta(hours=3),
                "status": "Picked Up",
                "otp": "2957",
                "pickup_location": "CST Terminus, Mumbai",
                "drop_location": "Worli Sea Face, Mumbai",
                "distance_km": Decimal("11.30"),
                "fare_amount": Decimal("350.00"),
                "payment_method": "Pending",
                "payment_status": "Pending",
                "payment_id": "",
            },
            {
                "user": users[1],
                "taxi": taxis[0],
                "date": now - timedelta(hours=1),
                "status": "Approved",
                "otp": "9410",
                "pickup_location": "Sindhu Bhavan Road, Ahmedabad",
                "drop_location": "Sabarmati Riverfront, Ahmedabad",
                "distance_km": Decimal("8.10"),
                "fare_amount": Decimal("240.00"),
                "payment_method": "Pending",
                "payment_status": "Pending",
                "payment_id": "",
            },
            {
                "user": users[2],
                "taxi": taxis[2],
                "date": now - timedelta(minutes=20),
                "status": "Pending",
                "otp": "3769",
                "pickup_location": "Bandra Station, Mumbai",
                "drop_location": "Lower Parel, Mumbai",
                "distance_km": Decimal("6.90"),
                "fare_amount": Decimal("190.00"),
                "payment_method": "Pending",
                "payment_status": "Pending",
                "payment_id": "",
            },
        ]

        created_bookings = 0
        for b_data in bookings_seed:
            exists = Booking.objects.filter(
                user=b_data["user"],
                taxi=b_data["taxi"],
                otp=b_data["otp"],
            ).exists()
            if not exists:
                Booking.objects.create(**b_data)
                created_bookings += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Seed data ready: 1 admin, {len(users)} users, {len(drivers)} drivers, "
                f"{len(taxis)} taxis, {created_bookings} new bookings created."
            )
        )
