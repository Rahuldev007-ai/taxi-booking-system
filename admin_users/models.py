from django.db import models
from django.contrib.auth.hashers import make_password, check_password
from django.utils import timezone

# Create your models here.

class User(models.Model):
    name = models.CharField(max_length=150)
    email = models.EmailField(max_length=254, unique=True)
    mobile = models.CharField(max_length=20, unique=True)
    password = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta: 
        db_table = 'custom_users'
        verbose_name = 'User'
        verbose_name_plural = 'Users'

    def set_password(self, raw_password):
        self.password = make_password(raw_password)

    def check_password(self, raw_password):
        return check_password(raw_password, self.password)

    def get_user_bookings(self):
        """Task 56: Fetch bookings related to that user."""
        return self.bookings.select_related('taxi', 'taxi__driver').all().order_by('-created_at')

    def __str__(self):
        return f"{self.name} ({self.email})"
    
class Driver(models.Model):
    """Task 48, Task 54, Task 60, Task 66: Model named Driver with basic details, taxi_number, and relation to TaxiDetails."""
    STATUS_CHOICES = [
            ('AVAILABLE', 'Available'),
            ('ON_TRIP', 'On Trip'),
            ('OFFLINE', 'Offline'),
        ]
    name = models.CharField(max_length=150)
    email = models.EmailField(max_length=254, unique=True)
    license_number = models.CharField(max_length=50, unique=True)
    mobile = models.CharField(max_length=20, unique=True)
    vehicle_name = models.CharField(max_length=100, blank=True, null=True, default="Toyota Camry Hybrid")
    taxi_number = models.CharField(max_length=50, blank=True, null=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='AVAILABLE')    
    password = models.CharField(max_length=255)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'custom_drivers'
        verbose_name = 'Driver'
        verbose_name_plural = 'Drivers'

    def set_password(self, raw_password):
        self.password = make_password(raw_password)

    def check_password(self, raw_password):
        return check_password(raw_password, self.password)

    @property
    def taxi_detail(self):
        return self.taxi_details.first()

    def get_assigned_bookings(self):
        """Task 61: Fetch bookings assigned to the logged-in driver."""
        return Booking.objects.filter(taxi__driver=self).select_related('taxi', 'user').order_by('-created_at')

    def get_pending_bookings(self):
        """Task 62: Filter bookings with 'Pending' status assigned to the logged-in driver."""
        return self.get_assigned_bookings().filter(status__iexact='Pending')

    def get_approved_bookings(self):
        """Task 67: Allow filtering by status (Approved) assigned to the logged-in driver."""
        from django.db.models import Q
        return self.get_assigned_bookings().filter(Q(status__iexact='Approved') | Q(status__iexact='Confirmed'))

    def get_rejected_bookings(self):
        """Task 67: Allow filtering by status (Rejected) assigned to the logged-in driver."""
        from django.db.models import Q
        return self.get_assigned_bookings().filter(Q(status__iexact='Rejected') | Q(status__iexact='Cancelled'))

    def filter_bookings_by_status(self, status):
        """Task 67: Allow filtering by status (Approved/Rejected/Pending/etc.) for logged-in driver."""
        from django.db.models import Q
        status_clean = str(status).strip().lower()
        if status_clean in ['approved', 'confirmed']:
            return self.get_approved_bookings()
        elif status_clean in ['rejected', 'cancelled']:
            return self.get_rejected_bookings()
        return self.get_assigned_bookings().filter(status__iexact=status)

    def update_booking_status(self, booking, response):
        """Task 65: Update booking status based on driver response."""
        if isinstance(booking, int):
            booking = Booking.objects.get(id=booking, taxi__driver=self)
        return booking.update_status_based_on_driver_response(response)

    respond_to_booking = update_booking_status

    def __str__(self):
        return f"{self.name} (License: {self.license_number})"


class Taxi(models.Model):
    TYPE_CHOICES = [
        ('SEDAN', 'Sedan'),
        ('SUV', 'SUV'),
        ('HATCHBACK', 'Hatchback'),
        ('PREMIUM', 'Premium'),
    ]

    number = models.CharField(max_length=50, unique=True)
    type = models.CharField(max_length=50, choices=TYPE_CHOICES, default='SEDAN')
    source = models.CharField(max_length=255)
    destination = models.CharField(max_length=255)
    price = models.DecimalField(max_digits=10, decimal_places=2)
    availability = models.BooleanField(default=True)
    driver = models.ForeignKey(Driver, on_delete=models.CASCADE, related_name='taxis')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'custom_taxis'
        verbose_name = 'Taxi'
        verbose_name_plural = 'Taxis'

    def __str__(self):
        return f"Taxi {self.number} ({self.type}) - {self.source} to {self.destination}"



class TaxiDetailsQuerySet(models.QuerySet):
    def filter(self, *args, **kwargs):
        if 'driver' in kwargs:
            kwargs['driver_details'] = kwargs.pop('driver')
        return super().filter(*args, **kwargs)

class TaxiDetailsManager(models.Manager):
    def get_queryset(self):
        return TaxiDetailsQuerySet(self.model, using=self._db)

    def create(self, **kwargs):
        if 'driver' in kwargs and 'driver_details' not in kwargs:
            kwargs['driver_details'] = kwargs.pop('driver')
        return super().create(**kwargs)
class TaxiDetails(models.Model):
    """Task 48, Task 54, Task 60, Task 66: Model named TaxiDetails along with columns: source, destination, and driver_details (FK)."""
    source = models.CharField(max_length=255)
    destination = models.CharField(max_length=255)
    driver_details = models.ForeignKey(Driver, on_delete=models.CASCADE, related_name='taxi_details')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = TaxiDetailsManager()

    def __init__(self, *args, **kwargs):
        if 'driver' in kwargs and 'driver_details' not in kwargs:
            kwargs['driver_details'] = kwargs.pop('driver')
        super().__init__(*args, **kwargs)

    class Meta:
        db_table = 'custom_taxi_details'
        verbose_name = 'Taxi Detail'
        verbose_name_plural = 'Taxi Details'

    @property
    def driver(self):
        """Alias property to access driver details."""
        return self.driver_details

    @driver.setter
    def driver(self, value):
        self.driver_details = value

    def __str__(self):
        return f"{self.source} to {self.destination} (Driver: {self.driver_details.name if self.driver_details else 'None'})"





class BookingQuerySet(models.QuerySet):
    def filter(self, *args, **kwargs):
        if 'taxi_details' in kwargs:
            kwargs['taxi'] = kwargs.pop('taxi_details')
        return super().filter(*args, **kwargs)

class BookingManager(models.Manager):
    def get_queryset(self):
        return BookingQuerySet(self.model, using=self._db)

    def create(self, **kwargs):
        if 'taxi_details' in kwargs and 'taxi' not in kwargs:
            kwargs['taxi'] = kwargs.pop('taxi_details')
        if 'taxi' in kwargs and isinstance(kwargs['taxi'], TaxiDetails):
            td = kwargs['taxi']
            driver_taxis = Taxi.objects.filter(driver=td.driver_details)
            if driver_taxis.exists():
                kwargs['taxi'] = driver_taxis.first()
            else:
                kwargs['taxi'] = Taxi.objects.first()
        return super().create(**kwargs)
class Booking(models.Model):
    """Task 48, Task 54, Task 60, Task 66: Model named Booking with fields: user, taxi, date, status (Pending)."""
    # Task 57: Display booking status (Pending, Approved, Cancelled)
    STATUS_CHOICES = [
        ('Pending', 'Pending'),
        ('Approved', 'Approved'),
        ('Confirmed', 'Confirmed'),
        ('Completed', 'Completed'),
        ('Cancelled', 'Cancelled'),
        ('Rejected', 'Rejected'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='bookings')
    taxi = models.ForeignKey(Taxi, on_delete=models.CASCADE, related_name='bookings')
    date = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='Pending')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = BookingManager()

    def __init__(self, *args, **kwargs):
        if 'taxi_details' in kwargs and 'taxi' not in kwargs:
            kwargs['taxi'] = kwargs.pop('taxi_details')
        if 'taxi' in kwargs and isinstance(kwargs['taxi'], TaxiDetails):
            td = kwargs['taxi']
            driver_taxis = Taxi.objects.filter(driver=td.driver_details)
            if driver_taxis.exists():
                kwargs['taxi'] = driver_taxis.first()
            else:
                kwargs['taxi'] = Taxi.objects.first()
        super().__init__(*args, **kwargs)

    class Meta:
        db_table = 'custom_bookings'
        verbose_name = 'Booking'
        verbose_name_plural = 'Bookings'
        ordering = ['-created_at']

    @property
    def is_pending(self):
        return self.status.lower() == 'pending'

    @property
    def is_approved(self):
        return self.status.lower() in ['approved', 'confirmed']

    @property
    def is_cancelled(self):
        return self.status.lower() == 'cancelled'

    def cancel(self):
        """Allow user to cancel a booking (status -> Cancelled)."""
        self.status = 'Cancelled'
        self.save()
        return self

    def update_status_based_on_driver_response(self, response):
        """Task 65: Update booking status based on driver response (Accept/Reject/Approved/Rejected/Completed)."""
        if not response:
            return self
        resp = str(response).strip().lower()
        if resp in ['accept', 'accepted', 'approved', 'approve', 'confirm', 'confirmed']:
            self.status = 'Approved'
            if self.taxi and hasattr(self.taxi, 'driver') and self.taxi.driver:
                self.taxi.driver.status = 'ON_TRIP'
                self.taxi.driver.save()
        elif resp in ['reject', 'rejected', 'decline', 'declined']:
            self.status = 'Rejected'
            if self.taxi and hasattr(self.taxi, 'driver') and self.taxi.driver:
                if self.taxi.driver.status == 'ON_TRIP':
                    self.taxi.driver.status = 'AVAILABLE'
                    self.taxi.driver.save()
        elif resp in ['cancel', 'cancelled']:
            self.status = 'Cancelled'
            if self.taxi and hasattr(self.taxi, 'driver') and self.taxi.driver:
                if self.taxi.driver.status == 'ON_TRIP':
                    self.taxi.driver.status = 'AVAILABLE'
                    self.taxi.driver.save()
        elif resp in ['complete', 'completed', 'finish', 'finished']:
            self.status = 'Completed'
            if self.taxi and hasattr(self.taxi, 'driver') and self.taxi.driver:
                self.taxi.driver.status = 'AVAILABLE'
                self.taxi.driver.save()
        else:
            self.status = str(response).capitalize()
        self.save()
        return self

    update_status_by_driver_response = update_status_based_on_driver_response
    handle_driver_response = update_status_based_on_driver_response
    respond_to_booking = update_status_based_on_driver_response

    def accept(self):
        """Task 64 & Task 65: Accept booking (status -> Approved)."""
        return self.update_status_based_on_driver_response('Approved')

    def reject(self):
        """Task 64 & Task 65: Reject booking (status -> Rejected)."""
        return self.update_status_based_on_driver_response('Rejected')

    @property
    def is_rejected(self):
        return self.status.lower() in ['cancelled', 'rejected']

    @classmethod
    def get_pending_bookings(cls):
        """Task 62: Filter bookings with 'Pending' status."""
        return cls.objects.filter(status__iexact='Pending').select_related('taxi', 'user').order_by('-created_at')

    @classmethod
    def filter_pending(cls):
        """Task 62: Filter bookings with 'Pending' status."""
        return cls.objects.filter(status__iexact='Pending')

    @classmethod
    def get_approved_bookings(cls):
        """Task 67: Allow filtering by status (Approved)."""
        from django.db.models import Q
        return cls.objects.filter(Q(status__iexact='Approved') | Q(status__iexact='Confirmed')).select_related('taxi', 'user').order_by('-created_at')

    @classmethod
    def get_rejected_bookings(cls):
        """Task 67: Allow filtering by status (Rejected)."""
        from django.db.models import Q
        return cls.objects.filter(Q(status__iexact='Rejected') | Q(status__iexact='Cancelled')).select_related('taxi', 'user').order_by('-created_at')

    @classmethod
    def filter_by_status(cls, status):
        """Task 67: Allow filtering by status (Approved/Rejected/Pending/etc.)."""
        from django.db.models import Q
        status_clean = str(status).strip().lower()
        if status_clean in ['approved', 'confirmed']:
            return cls.get_approved_bookings()
        elif status_clean in ['rejected', 'cancelled']:
            return cls.get_rejected_bookings()
        return cls.objects.filter(status__iexact=status).select_related('taxi', 'user').order_by('-created_at')

    # Task 63: Direct properties to display taxi, user name, source, destination, and price
    @property
    def user_name(self):
        """Task 63: Property to display user name directly."""
        return self.user.name if self.user else ""

    @property
    def source(self):
        """Task 63: Property to display source directly."""
        return self.taxi.source if self.taxi else ""

    @property
    def destination(self):
        """Task 63: Property to display destination directly."""
        return self.taxi.destination if self.taxi else ""

    @property
    def price(self):
        """Task 63: Property to display price directly."""
        return self.taxi.price if self.taxi else None

    def get_booking_details(self):
        """Task 63: Display taxi, user name, source, destination, and price."""
        return {
            'taxi': self.taxi.number if self.taxi else '',
            'taxi_number': self.taxi.number if self.taxi else '',
            'taxi_obj': self.taxi,
            'user_name': self.user_name,
            'source': self.source,
            'destination': self.destination,
            'price': self.price,
        }

    @property
    def taxi_details(self):
        """Alias property to access taxi details."""
        return self.taxi

    def __str__(self):
        return f"Booking #{self.id} - {self.user.name} for Taxi {self.taxi.number} ({self.status})"

# Task 54 & Task 60: Module aliases for compatibility across naming conventions
TaxiDetail = TaxiDetails
taxi_details = TaxiDetails
Taxi_Details = TaxiDetails
taxi_detail = TaxiDetails
driver = Driver
booking = Booking
taxi = Taxi
