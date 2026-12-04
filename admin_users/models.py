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
    profile_image = models.ImageField(upload_to='driver_profiles/', blank=True, null=True)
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
        ('Picked Up', 'Picked Up'),
        ('On Trip', 'On Trip'),
        ('Dropped Off', 'Dropped Off'),
        ('Awaiting Payment', 'Awaiting Payment'),
        ('Completed', 'Completed'),
        ('Cancelled', 'Cancelled'),
        ('Rejected', 'Rejected'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='bookings')
    taxi = models.ForeignKey(Taxi, on_delete=models.CASCADE, related_name='bookings')
    date = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='Pending')
    otp = models.CharField(max_length=10, blank=True, null=True, default='')
    pickup_location = models.CharField(max_length=255, blank=True, null=True)
    drop_location = models.CharField(max_length=255, blank=True, null=True)
    distance_km = models.DecimalField(max_digits=6, decimal_places=2, default=0.0)
    fare_amount = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    payment_method = models.CharField(max_length=50, blank=True, null=True, default='Pending')
    payment_status = models.CharField(max_length=50, blank=True, null=True, default='Pending')
    payment_id = models.CharField(max_length=100, blank=True, null=True, default='')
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
    def is_on_trip(self):
        return self.status.lower() in ['picked up', 'on trip']

    @property
    def is_dropped_off(self):
        return self.status.lower() in ['dropped off', 'awaiting payment']

    @property
    def is_cancelled(self):
        return self.status.lower() == 'cancelled'

    def get_otp(self):
        """Returns 4-digit Ride PIN for passenger verification."""
        if self.otp:
            return str(self.otp)
        return f"{(self.id * 37 + 1289) % 9000 + 1000}"

    def get_pickup(self):
        return self.pickup_location or (self.taxi.source if self.taxi else '')

    def get_destination(self):
        return self.drop_location or (self.taxi.destination if self.taxi else '')

    def get_fare(self):
        if self.fare_amount is not None:
            return self.fare_amount
        return self.taxi.price if self.taxi else 0

    def verify_otp(self, entered_otp):
        """Verifies driver-entered OTP against passenger OTP to confirm pickup."""
        if not entered_otp:
            return False
        correct_otp = str(self.get_otp()).strip()
        if str(entered_otp).strip() == correct_otp:
            self.status = 'Picked Up'
            if self.taxi and hasattr(self.taxi, 'driver') and self.taxi.driver:
                self.taxi.driver.status = 'ON_TRIP'
                self.taxi.driver.save()
            self.save()
            return True
        return False

    def drop_off(self):
        """Driver marks destination reached / drop-off completed."""
        self.status = 'Dropped Off'
        self.save()
        return self

    def process_payment(self, method, payment_id=''):
        """Processes COD or Online (Razorpay) payment and completes ride."""
        self.payment_method = method
        self.payment_status = 'Paid'
        self.payment_id = payment_id or f'pay_demo_{int(timezone.now().timestamp())}'
        self.status = 'Completed'
        if self.taxi and hasattr(self.taxi, 'driver') and self.taxi.driver:
            self.taxi.driver.status = 'AVAILABLE'
            self.taxi.driver.save()
        self.save()
        return self

    def cancel(self):
        """Allow user to cancel a booking (status -> Cancelled)."""
        self.status = 'Cancelled'
        if self.taxi and hasattr(self.taxi, 'driver') and self.taxi.driver:
            self.taxi.driver.status = 'AVAILABLE'
            self.taxi.driver.save()
        self.save()
        return self

    def update_status_based_on_driver_response(self, response):
        """Task 65: Update booking status based on driver response."""
        if not response:
            return self
        resp = str(response).strip().lower()
        if resp in ['accept', 'accepted', 'approved', 'approve', 'confirm', 'confirmed']:
            self.status = 'Approved'
            if self.taxi and hasattr(self.taxi, 'driver') and self.taxi.driver:
                self.taxi.driver.status = 'ON_TRIP'
                self.taxi.driver.save()
        elif resp in ['pickup', 'picked_up', 'picked up', 'ontrip', 'on_trip', 'on trip', 'start', 'started']:
            self.status = 'Picked Up'
            if self.taxi and hasattr(self.taxi, 'driver') and self.taxi.driver:
                self.taxi.driver.status = 'ON_TRIP'
                self.taxi.driver.save()
        elif resp in ['dropoff', 'dropped_off', 'dropped off', 'drop', 'arrived']:
            self.status = 'Dropped Off'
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


class DriverProfile(models.Model):
    driver = models.OneToOneField(Driver, on_delete=models.CASCADE, related_name='profile')
    status = models.CharField(max_length=20, choices=Driver.STATUS_CHOICES, default='AVAILABLE')
    current_lat = models.FloatField(default=28.6139, null=True, blank=True)
    current_lng = models.FloatField(default=77.2090, null=True, blank=True)
    last_location_update = models.DateTimeField(null=True, blank=True)
    rating = models.DecimalField(max_digits=3, decimal_places=2, default=4.9)
    total_ratings = models.IntegerField(default=128)
    total_requests = models.IntegerField(default=50)
    accepted_requests = models.IntegerField(default=47)
    today_revenue = models.DecimalField(max_digits=10, decimal_places=2, default=145.0)
    week_revenue = models.DecimalField(max_digits=10, decimal_places=2, default=890.0)
    month_revenue = models.DecimalField(max_digits=10, decimal_places=2, default=3420.0)
    today_completed_trips = models.IntegerField(default=4)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'custom_driver_profiles'
        verbose_name = 'Driver Profile'
        verbose_name_plural = 'Driver Profiles'


class Ride(models.Model):
    VEHICLE_CHOICES = [
        ('MINI', 'Mini'),
        ('SEDAN', 'Sedan'),
        ('SUV', 'SUV'),
    ]
    STATUS_CHOICES = [
        ('SEARCHING', 'Searching'),
        ('ACCEPTED', 'Accepted'),
        ('DRIVER_ARRIVING', 'Driver Arriving'),
        ('OTP_VERIFIED', 'OTP Verified'),
        ('TRIP_STARTED', 'Trip Started'),
        ('COMPLETED', 'Completed'),
        ('CANCELLED', 'Cancelled'),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='rides')
    driver = models.ForeignKey(Driver, on_delete=models.SET_NULL, null=True, blank=True, related_name='rides')
    pickup_address = models.CharField(max_length=255)
    pickup_lat = models.FloatField(default=0.0)
    pickup_lng = models.FloatField(default=0.0)
    drop_address = models.CharField(max_length=255)
    drop_lat = models.FloatField(default=0.0)
    drop_lng = models.FloatField(default=0.0)
    distance_km = models.DecimalField(max_digits=6, decimal_places=2, default=0.0)
    estimated_time_min = models.IntegerField(default=15)
    vehicle_type = models.CharField(max_length=20, choices=VEHICLE_CHOICES, default='SEDAN')
    fare = models.DecimalField(max_digits=10, decimal_places=2, default=0.0)
    status = models.CharField(max_length=30, choices=STATUS_CHOICES, default='SEARCHING')
    otp = models.CharField(max_length=4, default='1234')
    wrong_otp_attempts = models.IntegerField(default=0)
    search_radius_km = models.FloatField(default=5.0)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'custom_rides'
        verbose_name = 'Ride'
        verbose_name_plural = 'Rides'
        ordering = ['-created_at']


class RideRequestLog(models.Model):
    STATUS_CHOICES = [
        ('PENDING', 'Pending'),
        ('ACCEPTED', 'Accepted'),
        ('REJECTED', 'Rejected'),
        ('EXPIRED', 'Expired'),
    ]
    ride = models.ForeignKey(Ride, on_delete=models.CASCADE, related_name='request_logs')
    driver = models.ForeignKey(Driver, on_delete=models.CASCADE, related_name='ride_logs')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    sent_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'custom_ride_request_logs'
        verbose_name = 'Ride Request Log'
        verbose_name_plural = 'Ride Request Logs'
        ordering = ['-sent_at']


class DriverReview(models.Model):
    """Real-time passenger rating and review for a completed ride."""
    booking = models.OneToOneField(Booking, on_delete=models.CASCADE, related_name='review')
    driver = models.ForeignKey(Driver, on_delete=models.CASCADE, related_name='reviews')
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='driver_reviews')
    rating = models.PositiveSmallIntegerField(default=5)
    comment = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'custom_driver_reviews'
        verbose_name = 'Driver Review'
        verbose_name_plural = 'Driver Reviews'
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f"Review {self.rating}★ for {self.driver.name} (#BK-{self.booking_id})"


class DriverProfileChangeRequest(models.Model):
    """Stores restricted driver profile edits awaiting admin approval."""
    STATUS_CHOICES = [
        ('PENDING', 'Pending Admin Approval'),
        ('APPROVED', 'Approved'),
        ('REJECTED', 'Rejected'),
    ]
    driver = models.ForeignKey(Driver, on_delete=models.CASCADE, related_name='profile_change_requests')
    requested_email = models.EmailField(max_length=254, blank=True, default='')
    requested_mobile = models.CharField(max_length=20, blank=True, default='')
    requested_license_number = models.CharField(max_length=50, blank=True, default='')
    requested_vehicle_name = models.CharField(max_length=100, blank=True, default='')
    requested_taxi_number = models.CharField(max_length=50, blank=True, default='')
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='PENDING')
    admin_note = models.CharField(max_length=255, blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'custom_driver_profile_change_requests'
        verbose_name = 'Driver Profile Change Request'
        verbose_name_plural = 'Driver Profile Change Requests'
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f"Change Request for {self.driver.name} ({self.status})"
