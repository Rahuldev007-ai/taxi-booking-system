from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from admin_users.models import User, Driver, Taxi, Booking, DriverReview, DriverProfileChangeRequest
from django.utils import timezone
from datetime import datetime, timedelta
from decimal import Decimal
from django.db.models import Q, Sum, Case, When, IntegerField, Avg
from django.contrib import messages
from django.core.mail import send_mail
from django.conf import settings
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
import base64
import hashlib
import hmac
import json
import math
import urllib.error
import urllib.parse
import urllib.request
# from django.contrib.auth.hashers import check_password

ACTIVE_ACCEPTED_STATUSES = ['Approved', 'Confirmed', 'Picked Up', 'On Trip', 'Dropped Off', 'Awaiting Payment']
ONGOING_RIDER_STATUSES = ['Pending'] + ACTIVE_ACCEPTED_STATUSES


def _driver_active_ride(driver_obj, exclude_booking_id=None):
    """Returns the driver's currently active accepted ride, if any."""
    if not driver_obj:
        return None
    qs = Booking.objects.filter(
        taxi__driver=driver_obj,
        status__in=ACTIVE_ACCEPTED_STATUSES,
    ).select_related('taxi', 'user').order_by('-created_at', '-id')
    if exclude_booking_id:
        qs = qs.exclude(id=exclude_booking_id)
    return qs.first()


def _sync_driver_availability(driver_obj):
    """Keeps driver.status synced: ON_TRIP while an accepted ride is active, AVAILABLE once freed."""
    if not driver_obj:
        return
    has_active = _driver_active_ride(driver_obj) is not None
    if has_active:
        if driver_obj.status != 'ON_TRIP':
            driver_obj.status = 'ON_TRIP'
            driver_obj.save()
    elif driver_obj.status == 'ON_TRIP':
        driver_obj.status = 'AVAILABLE'
        driver_obj.save()


def _order_driver_bookings_active_first(qs):
    """Orders driver roster with active accepted rides at the very top, then Pending, then historical."""
    return qs.annotate(
        active_priority=Case(
            When(status__in=ACTIVE_ACCEPTED_STATUSES, then=0),
            When(status__iexact='Pending', then=1),
            default=2,
            output_field=IntegerField(),
        )
    ).order_by('active_priority', '-created_at', '-id')


def user_register(request):
    if request.method == "POST":
        name = request. POST.get('name').strip()
        email = request.POST.get('email').strip()
        phone = request.POST.get('phone').strip()
        pws = request.POST.get("password").strip()
        cpws = request.POST.get('confirm_password').strip()
        
        form_data = {
            "name":name,
            "email":email,
            "phone":phone
        }
        
        if not name or not email or not phone or not pws or not cpws:
            return render(request,"pages/register.html",{
                'error_message':"All required fields must be filled out.",
                "form_data":form_data
            })
            
        if pws != cpws:
            return render(request, 'pages/register.html', {
                'error_message': 'Passwords do not match. Please try again.',
                'form_data': form_data
            })
            
        if len(pws) < 6:
            return render(request, 'pages/register.html', {
                'error_message': 'Password must be at least 6 characters long.',
                'form_data': form_data
            })
        
        if User.objects.filter(name__iexact=name).exists():
            error_message = f'Username "{name}" is already registered.'
        elif User.objects.filter(email__iexact=email).exists():
            error_message = f'Email "{email}" is already registered.'
        elif User.objects.filter(mobile=phone).exists():
            error_message = f'Phone number "{phone}" is already registered.'
        else:
            error_message = None

        if error_message:
            return render(request, 'pages/register.html', {
                'error_message': error_message,
                'form_data': form_data
            })  
            
        new_user = User.objects.create(
            name = name,
            email = email,
            mobile = phone
        ) 
        new_user.set_password(pws)
        new_user.save()
        return render(request, 'pages/register.html', {
            'success_message': f'Account for "{name}" registered successfully! You can now log in.'
        })
        
        
    return render(request,'pages/register.html')

def user_login(request):
    context = {}
    
    if request.method == "POST":
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '').strip()
        
        context['email'] = email
        
        if not email or not password:
            context['error_message'] = "Please enter both email and password."
            return render(request,"pages/login.html",context)
        
        user_obj = User.objects.filter(email__iexact=email).first()
        driver_obj = None
        if not user_obj:
            driver_obj = Driver.objects.filter(email__iexact=email).first()
        
        account = user_obj or driver_obj
        if not account:
            context['error_message'] = "Email not found."
            return render(request, "pages/login.html", context)

        if driver_obj and not driver_obj.is_active:
            context['error_message'] = "Your driver partner account is awaiting Admin approval. Please check back once approved."
            return render(request, "pages/login.html", context)
        
        if account.check_password(password):
            request.session["user_id"] = account.id
            request.session["user_name"] = account.name
            request.session["user_email"] = account.email
            request.session["is_driver"] = bool(driver_obj)
            
            messages.success(request, f"Welcome back, {account.name}! Login successful.")
            if driver_obj:
                return redirect('driver-dashboard')
            return redirect('user-dashboard')
        else:
            context['error_message'] = "Incorrect password. Please try again."
            return render(request, "pages/login.html", context)
        
    return render(request,"pages/login.html",context)

def user_logout(request):
    request.session.pop("user_id", None)
    request.session.pop("user_name", None)
    request.session.pop("user_email", None)
    request.session.pop("is_driver", None)
    messages.success(request, "Logged out successfully.")
    context={
        "success_message":"Logout successfully.."
    }
    return render(request,"pages/login.html",context)

def _geocode_place(query):
    """Best-effort fast geocode via Photon (free OSM geocoder) for server-side distance fallback."""
    if not query or len(query.strip()) < 2:
        return None
    try:
        url = f"https://photon.komoot.io/api/?q={urllib.parse.quote(query.strip())}&limit=1"
        req = urllib.request.Request(url, headers={"User-Agent": "CabZy-App/1.0"})
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8"))
                features = data.get("features") or []
                if features:
                    lon, lat = features[0]["geometry"]["coordinates"]
                    return float(lat), float(lon)
    except Exception:
        return None
    return None


def _haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    d_lat = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = (
        math.sin(d_lat / 2) ** 2
        + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(d_lon / 2) ** 2
    )
    return 2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def estimate_trip_details(source, destination):
    """
    Computes realistic distance (in km) and duration (in minutes) between pickup and dropoff.
    Uses real geocoding + Haversine road factor when locations resolve, with fast local fallbacks.
    """
    s = (source or '').strip().lower()
    d = (destination or '').strip().lower()

    if ('navrangpura' in s and 'thaltej' in d) or ('thaltej' in s and 'navrangpura' in d):
        return Decimal('7.8'), 18
    if ('airport' in s and 'bkc' in d) or ('bkc' in s and 'airport' in d):
        return Decimal('8.5'), 22
    if ('bandra' in s and 'cst' in d) or ('cst' in s and 'bandra' in d):
        return Decimal('16.4'), 38

    s_coords = _geocode_place(source)
    d_coords = _geocode_place(destination)
    if s_coords and d_coords:
        straight_km = _haversine_km(s_coords[0], s_coords[1], d_coords[0], d_coords[1])
        road_km = max(1.5, straight_km * 1.25)
        km = Decimal(str(round(road_km, 1)))
        duration = max(5, int(round(road_km * 1.8 + 4)))
        return km, duration

    if 'airport' in s or 'airport' in d:
        return Decimal('13.5'), 28

    seed = sum(ord(c) for c in (s + ':' + d)) if (s or d) else 42
    km = Decimal(str(round(4.8 + (seed % 120) / 10.0, 1)))
    duration = int(km * Decimal('2.2') + 5)
    return km, duration

def user_dashboard(request):
    if not request.session.get("user_id"):
        return render(request, "pages/login.html", {
            "error_message": "Unauthorized access. Please sign in.",
        })
    
    if request.session.get("is_driver"):
        return redirect('driver-dashboard')
    
    user_id = request.session.get("user_id")
    user_obj = get_object_or_404(User, id=user_id)

    # Task 56: Fetch bookings related to that user
    user_bookings = Booking.objects.filter(user=user_obj).select_related('taxi', 'taxi__driver').order_by('-created_at', '-id')

    # Allow user to cancel a booking (status -> Cancelled)
    if request.method == "POST" and request.POST.get('action') == 'cancel_booking':
        booking_id = request.POST.get('booking_id')
        b_obj = get_object_or_404(Booking, id=booking_id, user=user_obj)
        if b_obj.status.lower() in ['pending', 'approved', 'confirmed']:
            b_obj.status = 'Cancelled'
            b_obj.save()
            if b_obj.taxi and b_obj.taxi.driver:
                _sync_driver_availability(b_obj.taxi.driver)
            messages.success(request, f"Booking #BK-{b_obj.id} has been cancelled successfully. You can now book another ride.")
        else:
            messages.warning(request, f"Booking #BK-{b_obj.id} cannot be cancelled as it is already {b_obj.status}.")
        return redirect('user-dashboard')

    source = request.GET.get('source', '').strip()
    destination = request.GET.get('destination', '').strip()
    distance_param = (request.GET.get('distance_km') or '').strip()
    duration_param = (request.GET.get('duration_mins') or '').strip()
    selected_vehicle_type = (request.GET.get('vehicle_type') or '').strip().upper()

    searched = False
    matching_taxis = []
    route_distance = Decimal('0.0')
    route_duration = 0
    vehicle_counts = {'ALL': 0, 'HATCHBACK': 0, 'SEDAN': 0, 'SUV': 0, 'PREMIUM': 0}

    if source or destination:
        searched = True
        used_map_distance = False
        if distance_param:
            try:
                parsed_km = Decimal(distance_param)
                if parsed_km > 0:
                    route_distance = round(parsed_km, 1)
                    used_map_distance = True
            except Exception:
                pass

        if used_map_distance:
            try:
                route_duration = max(2, int(duration_param)) if duration_param else max(5, int(route_distance * Decimal('1.8') + 4))
            except Exception:
                route_duration = max(5, int(route_distance * Decimal('1.8') + 4))
        else:
            route_distance, route_duration = estimate_trip_details(source, destination)

        # Exclude drivers who are offline, on-trip, inactive, or currently assigned to another active rider
        busy_driver_ids = Booking.objects.filter(
            Q(status__iexact='Approved') |
            Q(status__iexact='Confirmed') |
            Q(status__iexact='Picked Up') |
            Q(status__iexact='On Trip') |
            Q(status__iexact='Dropped Off') |
            Q(status__iexact='Awaiting Payment')
        ).values_list('taxi__driver_id', flat=True).distinct()

        available_taxis = list(
            Taxi.objects.filter(
                availability=True,
                driver__is_active=True,
                driver__status='AVAILABLE',
            )
            .exclude(driver_id__in=busy_driver_ids)
            .select_related('driver')
            .order_by('price')
        )

        # Per-vehicle per-km rates & base fares
        class_rates = {
            'HATCHBACK': {'rate': Decimal('12.00'), 'base': Decimal('35.00'), 'eta': 3, 'dist': '0.8 km', 'class_name': 'Eco Mini Hatchback'},
            'SEDAN': {'rate': Decimal('16.00'), 'base': Decimal('50.00'), 'eta': 4, 'dist': '1.2 km', 'class_name': 'Executive Sedan'},
            'SUV': {'rate': Decimal('22.00'), 'base': Decimal('75.00'), 'eta': 6, 'dist': '1.8 km', 'class_name': 'Luxury SUV / XL'},
            'PREMIUM': {'rate': Decimal('28.00'), 'base': Decimal('110.00'), 'eta': 7, 'dist': '2.4 km', 'class_name': 'First Class Luxury'},
        }

        for idx, taxi in enumerate(available_taxis):
            taxi_type = (taxi.type or 'SEDAN').upper()
            rate_info = class_rates.get(taxi_type, class_rates['SEDAN'])
            calc_fare = rate_info['base'] + (rate_info['rate'] * route_distance)
            taxi.calculated_distance = route_distance
            taxi.calculated_duration = route_duration
            taxi.per_km_rate = rate_info['rate']
            taxi.base_fare = rate_info['base']
            taxi.calculated_fare = round(calc_fare, 2)
            taxi.is_long_distance = route_distance >= Decimal('50.0')
            taxi.driver_eta = f"{rate_info['eta'] + (idx % 2)} mins"
            taxi.driver_distance = f"{rate_info['dist']} away"
            taxi.vehicle_class_name = rate_info['class_name']
            taxi.pickup_query = source
            taxi.dest_query = destination
            if taxi_type in vehicle_counts:
                vehicle_counts[taxi_type] += 1

        available_taxis.sort(key=lambda t: t.calculated_fare)
        vehicle_counts['ALL'] = len(available_taxis)

        if selected_vehicle_type and selected_vehicle_type in ['HATCHBACK', 'SEDAN', 'SUV', 'PREMIUM']:
            matching_taxis = [t for t in available_taxis if (t.type or '').upper() == selected_vehicle_type]
        else:
            matching_taxis = available_taxis

    # Dynamic statistics & metrics for client site (no static mockup text/values)
    user_bookings_count = user_bookings.count()
    completed_bookings = user_bookings.filter(status__iexact='Completed')
    completed_rides_count = completed_bookings.count()

    active_bookings = user_bookings.filter(Q(status__iexact='Pending') | Q(status__iexact='Approved') | Q(status__iexact='Confirmed'))
    active_rides_count = active_bookings.count()

    approved_bookings = user_bookings.filter(Q(status__iexact='Approved') | Q(status__iexact='Confirmed'))
    approved_rides_count = approved_bookings.count()

    cancelled_bookings = user_bookings.filter(Q(status__iexact='Cancelled') | Q(status__iexact='Rejected'))
    cancelled_rides_count = cancelled_bookings.count()

    pending_rides_count = user_bookings.filter(status__iexact='Pending').count()

    # Expenses / fares calculation
    total_spent = user_bookings.aggregate(total=Sum('taxi__price'))['total'] or Decimal('0.00')
    completed_spent = completed_bookings.aggregate(total=Sum('taxi__price'))['total'] or Decimal('0.00')
    approved_spent = approved_bookings.aggregate(total=Sum('taxi__price'))['total'] or Decimal('0.00')
    pending_spent = user_bookings.filter(status__iexact='Pending').aggregate(total=Sum('taxi__price'))['total'] or Decimal('0.00')
    avg_spent = (total_spent / user_bookings_count) if user_bookings_count > 0 else Decimal('0.00')

    # Dynamic rider membership standing tier
    if user_bookings_count >= 20 or completed_rides_count >= 15:
        tier_name = "VIP Platinum Passenger"
        tier_target = 30
        tier_target_label = "Progress to Diamond Tier"
    elif user_bookings_count >= 10 or completed_rides_count >= 8:
        tier_name = "VIP Gold Passenger"
        tier_target = 20
        tier_target_label = "Progress to Platinum Tier"
    elif user_bookings_count >= 3 or completed_rides_count >= 2:
        tier_name = "Silver Passenger"
        tier_target = 10
        tier_target_label = "Progress to Gold Tier"
    else:
        tier_name = "Standard Passenger"
        tier_target = 3
        tier_target_label = "Progress to Silver Tier"

    tier_progress = min(100, int((user_bookings_count / tier_target) * 100)) if tier_target > 0 else 0

    # Fleet & platform statistics for the Stats Strip
    total_available_taxis = Taxi.objects.filter(availability=True).count()
    total_drivers = Driver.objects.filter(is_active=True).count()
    total_routes = Taxi.objects.values('source', 'destination').distinct().count()

    # Dynamic available fleet for fleet cards
    available_fleet = Taxi.objects.filter(availability=True).select_related('driver').order_by('price')[:6]

    # Active ongoing ride for the user
    active_ride = user_bookings.filter(
        status__in=['Pending', 'Approved', 'Confirmed', 'Picked Up', 'On Trip', 'Dropped Off', 'Awaiting Payment']
    ).first()

    context = {
        "user_obj": user_obj,
        "user_bookings": user_bookings,
        "user_bookings_count": user_bookings_count,
        "completed_rides_count": completed_rides_count,
        "active_rides_count": active_rides_count,
        "approved_rides_count": approved_rides_count,
        "cancelled_rides_count": cancelled_rides_count,
        "pending_rides_count": pending_rides_count,
        "total_spent": total_spent,
        "completed_spent": completed_spent,
        "approved_spent": approved_spent,
        "pending_spent": pending_spent,
        "avg_spent": avg_spent,
        "tier_name": tier_name,
        "tier_target": tier_target,
        "tier_target_label": tier_target_label,
        "tier_progress": tier_progress,
        "total_available_taxis": total_available_taxis,
        "total_drivers": total_drivers,
        "total_routes": total_routes,
        "available_fleet": available_fleet,
        "source": source,
        "destination": destination,
        "searched": searched,
        "matching_taxis": matching_taxis,
        "total_matches": len(matching_taxis) if searched else 0,
        "vehicle_counts": vehicle_counts,
        "selected_vehicle_type": selected_vehicle_type,
        "is_long_distance": route_distance >= Decimal('50.0') if searched else False,
        "route_distance": route_distance,
        "route_duration": route_duration,
        "active_ride": active_ride,
    }
    return render(request, "pages/dashboard.html", context)

def user_taxi_detail(request, taxi_id):
    if not request.session.get("user_id"):
        return render(request, "pages/login.html", {
            "error_message": "Unauthorized access. Please sign in.",
        })
    
    taxi_obj = get_object_or_404(Taxi.objects.select_related('driver'), id=taxi_id)
    return render(request, "pages/taxi_detail.html", {
        "taxi_obj": taxi_obj,
    })

def confirm_booking(request, taxi_id):
    if not request.session.get("user_id"):
        return render(request, "pages/login.html", {
            "error_message": "Unauthorized access. Please sign in to confirm booking.",
        })
    
    taxi_obj = get_object_or_404(Taxi.objects.select_related('driver'), id=taxi_id)
    user_obj = get_object_or_404(User, id=request.session.get("user_id"))

    if request.method == "POST":
        # Task 2: Save booking in the database with "Pending" status
        booking_date_raw = request.POST.get('booking_date', '').strip()
        booking_datetime = timezone.now()

        if booking_date_raw:
            try:
                # Handle 'YYYY-MM-DDTHH:MM' format from datetime-local input
                naive_dt = datetime.strptime(booking_date_raw, "%Y-%m-%dT%H:%M")
                booking_datetime = timezone.make_aware(naive_dt, timezone.get_current_timezone())
            except (ValueError, TypeError):
                try:
                    booking_datetime = datetime.fromisoformat(booking_date_raw)
                    if timezone.is_naive(booking_datetime):
                        booking_datetime = timezone.make_aware(booking_datetime, timezone.get_current_timezone())
                except Exception:
                    booking_datetime = timezone.now()

        # Create and persist booking with status "Pending"
        new_booking = Booking.objects.create(
            user=user_obj,
            taxi=taxi_obj,
            date=booking_datetime,
            status='Pending'
        )

        request.session['latest_booking_id'] = new_booking.id
        formatted_date = new_booking.date.strftime("%d %b %Y, %I:%M %p")
        status_msg = f"Your booking status : Pending. Booking Reference: #BK-{new_booking.id} • Assigned Taxi: {taxi_obj.number} • Date: {formatted_date}."
        messages.success(request, status_msg)

        # Task 3: Redirect to display booking confirmation page
        # Task 53: Redirect user to booking history
        return redirect('booking-history')
    
    # GET request: Show taxi detail with modal opened
    return render(request, "pages/taxi_detail.html", {
        "taxi_obj": taxi_obj,
        "show_confirm_modal": True,
    })

def booking_confirmation(request, booking_id):
    """Task 3: Display dedicated luxury booking confirmation page with booking reference, status, and details."""
    booking_obj = get_object_or_404(
        Booking.objects.select_related('taxi', 'taxi__driver', 'user'),
        id=booking_id
    )

    # 4-digit ride verification OTP for passenger security (synced with model OTP)
    ride_otp = booking_obj.get_otp() if hasattr(booking_obj, 'get_otp') else (booking_obj.otp or f"{(booking_obj.id * 37 + 1289) % 9000 + 1000}")

    return render(request, "pages/booking_confirmation.html", {
        "booking": booking_obj,
        "taxi_obj": booking_obj.taxi,
        "driver_obj": booking_obj.taxi.driver if booking_obj.taxi else None,
        "ride_otp": ride_otp,
    })


def booking_history(request):
    """Task 55 & Task 56: Fetch bookings related to that user with status filters and trip dossiers."""
    if not request.session.get("user_id"):
        return render(request, "pages/login.html", {
            "error_message": "Unauthorized access. Please sign in to view your booking history.",
        })
    
    if request.session.get("is_driver"):
        return redirect('driver-dashboard')

    user_id = request.session.get("user_id")
    user_obj = get_object_or_404(User, id=user_id)

    # Task 56: Fetch bookings related to that user
    all_bookings = Booking.objects.filter(user=user_obj).select_related('taxi', 'taxi__driver').order_by('-created_at', '-id')

    # Task 57: Support user action to cancel a ride
    if request.method == "POST" and request.POST.get('action') == 'cancel_booking':
        cancel_booking_id = request.POST.get('booking_id')
        b_obj = get_object_or_404(Booking, id=cancel_booking_id, user=user_obj)
        if b_obj.status.lower() in ['pending', 'approved', 'confirmed']:
            b_obj.status = 'Cancelled'
            b_obj.save()
            if b_obj.taxi and b_obj.taxi.driver:
                _sync_driver_availability(b_obj.taxi.driver)
            messages.success(request, f"Booking #BK-{b_obj.id} has been cancelled successfully. You can now book another ride.")
        else:
            messages.warning(request, f"Booking #BK-{b_obj.id} cannot be cancelled as it is already {b_obj.status}.")
        return redirect('booking-history')

    # Task 57 & Task 67: Display booking status counts (Pending, Approved, Cancelled, Rejected)
    total_count = all_bookings.count()
    pending_count = all_bookings.filter(status__iexact='Pending').count()
    approved_count = all_bookings.filter(Q(status__iexact='Approved') | Q(status__iexact='Confirmed')).count()
    confirmed_count = all_bookings.filter(status__iexact='Confirmed').count()
    completed_count = all_bookings.filter(status__iexact='Completed').count()
    cancelled_count = all_bookings.filter(status__iexact='Cancelled').count()
    rejected_count = all_bookings.filter(Q(status__iexact='Rejected') | Q(status__iexact='Cancelled')).count()

    # Server-side query parameter filter support (?status=pending / approved / cancelled / rejected)
    status_filter = request.GET.get('status', '').strip().lower()
    if status_filter == 'pending':
        bookings = all_bookings.filter(status__iexact='Pending')
    elif status_filter in ['approved', 'confirmed']:
        bookings = all_bookings.filter(Q(status__iexact='Approved') | Q(status__iexact='Confirmed'))
    elif status_filter in ['cancelled', 'rejected']:
        bookings = all_bookings.filter(Q(status__iexact='Cancelled') | Q(status__iexact='Rejected'))
    elif status_filter == 'completed':
        bookings = all_bookings.filter(status__iexact='Completed')
    else:
        status_filter = 'all'
        bookings = all_bookings

    latest_booking_id = request.session.get('latest_booking_id')

    return render(request, "pages/booking_history.html", {
        "user_obj": user_obj,
        "bookings": bookings,
        "user_bookings": all_bookings,
        "all_bookings": all_bookings,
        "total_bookings": total_count,
        "pending_count": pending_count,
        "approved_count": approved_count,
        "confirmed_count": confirmed_count,
        "completed_count": completed_count,
        "cancelled_count": cancelled_count,
        "rejected_count": rejected_count,
        "current_status_filter": status_filter,
        "latest_booking_id": latest_booking_id,
    })

def cancel_booking(request, booking_id):
    """Allow user to cancel a booking (status -> Cancelled)."""
    if not request.session.get("user_id"):
        return render(request, "pages/login.html", {
            "error_message": "Unauthorized access. Please sign in to cancel your booking.",
        })

    user_id = request.session.get("user_id")
    user_obj = get_object_or_404(User, id=user_id)
    booking_obj = get_object_or_404(Booking, id=booking_id, user=user_obj)

    if booking_obj.status.lower() in ['pending', 'approved', 'confirmed']:
        booking_obj.status = 'Cancelled'
        booking_obj.save()
        if booking_obj.taxi and booking_obj.taxi.driver:
            _sync_driver_availability(booking_obj.taxi.driver)
        messages.success(request, f"Booking #BK-{booking_obj.id} has been cancelled successfully.")
    elif booking_obj.status.lower() == 'cancelled':
        messages.info(request, f"Booking #BK-{booking_obj.id} is already cancelled.")
    else:
        messages.warning(request, f"Booking #BK-{booking_obj.id} cannot be cancelled as its status is {booking_obj.status}.")

    next_url = request.POST.get('next') or request.GET.get('next') or request.META.get('HTTP_REFERER')
    if next_url and 'login' not in next_url:
        return redirect(next_url)
    return redirect('booking-history')


def driver_dashboard(request):
    """Luxury Driver Partner Duty Console with Live Dispatch Roster and Trip Management."""
    if not request.session.get("user_id") or not request.session.get("is_driver"):
        return render(request, "pages/login.html", {
            "error_message": "Unauthorized access. Driver sign in required.",
        })
    
    driver_obj = get_object_or_404(Driver, id=request.session["user_id"])
    
    if request.method == "POST":
        # Handle Duty Status change
        new_status = request.POST.get("status", "").strip()
        if new_status in ['AVAILABLE', 'ON_TRIP', 'OFFLINE']:
            driver_obj.status = new_status
            driver_obj.save()
            messages.success(request, f"Duty status updated to {driver_obj.get_status_display()}.")
            return redirect('driver-dashboard')

        # Handle Trip Action (Accept/Complete/Cancel/Driver Response)
        booking_id = request.POST.get("booking_id")
        action = request.POST.get("driver_response") or request.POST.get("response") or request.POST.get("action")
        if booking_id and action:
            booking = get_object_or_404(Booking, id=booking_id, taxi__driver=driver_obj)
            action_clean = str(action).strip().lower()
            if action_clean in ["confirm", "accept", "approve", "approved"]:
                existing_active = _driver_active_ride(driver_obj, exclude_booking_id=booking.id)
                if existing_active:
                    messages.error(request, f"Cannot accept #BK-{booking.id}. You already have an active ride (#BK-{existing_active.id}). Complete it or wait for rider cancellation first.")
                    return redirect('driver-dashboard')
            booking.update_status_based_on_driver_response(action)
            _sync_driver_availability(driver_obj)
            if action_clean in ["confirm", "accept", "approve", "approved"]:
                messages.success(request, f"Ride #BK-{booking.id} accepted! Status updated to {booking.status}. Safe driving!")
            elif action_clean in ["complete", "completed"]:
                messages.success(request, f"Ride #BK-{booking.id} completed successfully! Fare recorded in wallet.")
            elif action_clean in ["cancel", "reject", "decline", "rejected"]:
                messages.warning(request, f"Ride #BK-{booking.id} has been marked as {booking.status}.")
            return redirect('driver-dashboard')

    # Fetch assigned taxis for this driver
    assigned_taxis = Taxi.objects.filter(driver=driver_obj)
    primary_taxi = assigned_taxis.first()

    # Fetch real bookings assigned to this driver's taxi, with accepted/active rides at the top
    assigned_bookings = _order_driver_bookings_active_first(
        Booking.objects.filter(taxi__driver=driver_obj).select_related('taxi', 'user')
    )
    active_driver_ride = _driver_active_ride(driver_obj)

    # Task 62: Filter bookings with 'Pending' status and other states
    status_filter = request.GET.get('status', '').strip().lower()
    display_bookings = assigned_bookings
    if status_filter == 'pending':
        display_bookings = assigned_bookings.filter(status__iexact='Pending')
    elif status_filter in ['confirmed', 'approved', 'active']:
        display_bookings = assigned_bookings.filter(Q(status__iexact='Confirmed') | Q(status__iexact='Approved'))
    elif status_filter in ['rejected', 'cancelled']:
        display_bookings = assigned_bookings.filter(Q(status__iexact='Rejected') | Q(status__iexact='Cancelled'))
    elif status_filter == 'completed':
        display_bookings = assigned_bookings.filter(status__iexact='Completed')

    total_assigned = assigned_bookings.count()
    pending_count = assigned_bookings.filter(status__iexact='Pending').count()
    active_count = assigned_bookings.filter(Q(status__iexact='Confirmed') | Q(status__iexact='Approved')).count()
    approved_count = active_count
    rejected_count = assigned_bookings.filter(Q(status__iexact='Rejected') | Q(status__iexact='Cancelled')).count()
    cancelled_count = rejected_count
    completed_count = assigned_bookings.filter(status__iexact='Completed').count()

    # Calculate earnings from completed trips
    completed_qs = assigned_bookings.filter(status__iexact='Completed')
    completed_earnings = sum(float(b.get_fare()) for b in completed_qs)
    today_earnings = int(completed_earnings)

    # 7-day chart data for Driver Dashboard
    today = timezone.localdate()
    chart_labels = []
    chart_earnings = []
    chart_rides = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        day_bookings = [b for b in completed_qs if timezone.localtime(b.date).date() == day]
        chart_labels.append(day.strftime("%d %b"))
        chart_earnings.append(round(sum(float(b.get_fare()) for b in day_bookings), 2))
        chart_rides.append(len(day_bookings))

    # Pending rider requests for the circular notification icon
    pending_requests = list(assigned_bookings.filter(status__iexact='Pending')[:10])

    # Real-time rider reviews (latest first)
    driver_reviews = list(
        DriverReview.objects.filter(driver=driver_obj)
        .select_related('user', 'booking')
        .order_by('-created_at', '-id')[:6]
    )
    rating_agg = DriverReview.objects.filter(driver=driver_obj).aggregate(avg=Avg('rating'))
    avg_rating = round(float(rating_agg['avg']), 1) if rating_agg['avg'] else 5.0
    total_reviews = DriverReview.objects.filter(driver=driver_obj).count()

    return render(request, "pages/driver_dashboard.html", {
        "driver_obj": driver_obj,
        "assigned_taxis": assigned_taxis,
        "primary_taxi": primary_taxi,
        "bookings": display_bookings,
        "total_assigned": total_assigned,
        "pending_count": pending_count,
        "active_count": active_count,
        "approved_count": approved_count,
        "rejected_count": rejected_count,
        "cancelled_count": cancelled_count,
        "status_filter": status_filter,
        "completed_count": completed_count,
        "today_earnings": today_earnings,
        "active_driver_ride": active_driver_ride,
        "pending_requests": pending_requests,
        "chart_labels_json": json.dumps(chart_labels),
        "chart_earnings_json": json.dumps(chart_earnings),
        "chart_rides_json": json.dumps(chart_rides),
        "driver_reviews": driver_reviews,
        "avg_rating": avg_rating,
        "total_reviews": total_reviews,
    })

def driver_profile(request):
    if not request.session.get("user_id") or not request.session.get("is_driver"):
        return render(request, "pages/login.html", {
            "error_message": "Unauthorized access. Driver sign in required.",
        })
    
    driver_obj = get_object_or_404(Driver, id=request.session["user_id"])

    if request.method == "POST":
        new_name = (request.POST.get("name") or "").strip()
        new_image = request.FILES.get("profile_image")

        direct_updated = False
        if new_name and new_name != driver_obj.name:
            driver_obj.name = new_name
            request.session["user_name"] = new_name
            direct_updated = True
        if new_image:
            driver_obj.profile_image = new_image
            direct_updated = True
        if direct_updated:
            driver_obj.save()

        # Restricted fields require Admin Approval
        req_email = (request.POST.get("email") or "").strip().lower()
        req_mobile = (request.POST.get("mobile") or "").strip()
        req_license = (request.POST.get("license_number") or "").strip()
        req_vehicle = (request.POST.get("vehicle_name") or "").strip()
        req_taxi_num = (request.POST.get("taxi_number") or "").strip()

        has_restricted_changes = any([
            req_email and req_email != (driver_obj.email or "").lower(),
            req_mobile and req_mobile != (driver_obj.mobile or ""),
            req_license and req_license != (driver_obj.license_number or ""),
            req_vehicle and req_vehicle != (driver_obj.vehicle_name or ""),
            req_taxi_num and req_taxi_num != (driver_obj.taxi_number or ""),
        ])

        if has_restricted_changes:
            # Supersede any older pending request for this driver
            DriverProfileChangeRequest.objects.filter(driver=driver_obj, status="PENDING").update(status="REJECTED")
            DriverProfileChangeRequest.objects.create(
                driver=driver_obj,
                requested_email=req_email or driver_obj.email,
                requested_mobile=req_mobile or driver_obj.mobile,
                requested_license_number=req_license or driver_obj.license_number,
                requested_vehicle_name=req_vehicle or (driver_obj.vehicle_name or ""),
                requested_taxi_number=req_taxi_num or (driver_obj.taxi_number or ""),
                status="PENDING",
            )
            if direct_updated:
                messages.success(request, "Name/photo updated immediately. Other field changes have been sent to Admin for approval.")
            else:
                messages.info(request, "Restricted field changes submitted and awaiting Admin approval.")
        elif direct_updated:
            messages.success(request, "Profile name/photo updated successfully.")
        else:
            messages.info(request, "No changes were detected.")
        return redirect("driver-profile")

    pending_change_request = DriverProfileChangeRequest.objects.filter(
        driver=driver_obj, status="PENDING"
    ).first()
    
    return render(request, "pages/driver_profile.html", {
        "driver_obj": driver_obj,
        "pending_change_request": pending_change_request,
    })


def driver_bookings(request):
    """Task 61: Create view to fetch bookings assigned to the logged-in driver."""
    if not request.session.get("user_id") or not request.session.get("is_driver"):
        return render(request, "pages/login.html", {
            "error_message": "Unauthorized access. Driver sign in required.",
        })

    driver_obj = get_object_or_404(Driver, id=request.session["user_id"])

    # Handle Trip Action (Accept/Complete/Cancel)
    if request.method == "POST":
        booking_id = request.POST.get("booking_id")
        action = request.POST.get("driver_response") or request.POST.get("response") or request.POST.get("action")
        if booking_id and action:
            booking = get_object_or_404(Booking, id=booking_id, taxi__driver=driver_obj)
            action_clean = str(action).strip().lower()
            if action_clean in ["confirm", "accept", "approve", "approved"]:
                existing_active = _driver_active_ride(driver_obj, exclude_booking_id=booking.id)
                if existing_active:
                    messages.error(request, f"Cannot accept #BK-{booking.id}. You already have an active ride (#BK-{existing_active.id}). Complete it or wait for rider cancellation first.")
                    return redirect('driver-bookings')
            booking.update_status_based_on_driver_response(action)
            _sync_driver_availability(driver_obj)
            if action_clean in ["confirm", "accept", "approve", "approved"]:
                messages.success(request, f"Ride #BK-{booking.id} accepted! Status updated to {booking.status}.")
            elif action_clean in ["complete", "completed"]:
                messages.success(request, f"Ride #BK-{booking.id} completed successfully! Fare recorded in wallet.")
            elif action_clean in ["cancel", "reject", "decline", "rejected"]:
                messages.warning(request, f"Ride #BK-{booking.id} has been marked as {booking.status}.")
            return redirect('driver-bookings')

    # Fetch bookings assigned to the logged-in driver, with accepted/active rides at the top
    all_assigned_bookings = _order_driver_bookings_active_first(
        Booking.objects.filter(taxi__driver=driver_obj).select_related('taxi', 'user')
    )
    active_driver_ride = _driver_active_ride(driver_obj)

    # Support query parameter filtering (status and search)
    status_filter = request.GET.get('status', '').strip().lower()
    q = request.GET.get('q', '').strip()

    bookings = all_assigned_bookings
    if status_filter in ['pending', 'approved', 'confirmed', 'completed', 'cancelled', 'rejected']:
        if status_filter in ['approved', 'confirmed']:
            bookings = bookings.filter(Q(status__iexact='Approved') | Q(status__iexact='Confirmed'))
        elif status_filter in ['rejected', 'cancelled']:
            bookings = bookings.filter(Q(status__iexact='Rejected') | Q(status__iexact='Cancelled'))
        else:
            bookings = bookings.filter(status__iexact=status_filter)

    if q:
        bookings = bookings.filter(
            Q(user__name__icontains=q) |
            Q(user__mobile__icontains=q) |
            Q(taxi__source__icontains=q) |
            Q(taxi__destination__icontains=q) |
            Q(taxi__number__icontains=q) |
            Q(status__icontains=q)
        )

    # Metrics
    total_assigned = all_assigned_bookings.count()
    pending_count = all_assigned_bookings.filter(status__iexact='Pending').count()
    active_count = all_assigned_bookings.filter(Q(status__iexact='Confirmed') | Q(status__iexact='Approved')).count()
    approved_count = active_count
    completed_count = all_assigned_bookings.filter(status__iexact='Completed').count()
    cancelled_count = all_assigned_bookings.filter(Q(status__iexact='Cancelled') | Q(status__iexact='Rejected')).count()
    rejected_count = cancelled_count

    # Support JSON API response if requested
    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
        data = []
        for b in bookings:
            data.append({
                'id': b.id,
                'taxi': b.taxi.number if b.taxi else '',
                'taxi_number': b.taxi.number if b.taxi else '',
                'taxi_type': b.taxi.type if b.taxi else '',
                'user_name': b.user.name if b.user else '',
                'passenger_name': b.user.name if b.user else '',
                'passenger_phone': b.user.mobile if b.user else '',
                'source': b.taxi.source if b.taxi else '',
                'pickup': b.taxi.source if b.taxi else '',
                'destination': b.taxi.destination if b.taxi else '',
                'dropoff': b.taxi.destination if b.taxi else '',
                'price': str(b.taxi.price) if b.taxi else '0.00',
                'fare': str(b.taxi.price) if b.taxi else '0.00',
                'status': b.status,
                'date': b.date.strftime("%d %b %Y, %I:%M %p") if b.date else None,
            })
        return JsonResponse({
            'success': True,
            'driver_id': driver_obj.id,
            'driver_name': driver_obj.name,
            'total_bookings': total_assigned,
            'bookings': data
        })

    return render(request, "pages/driver_bookings.html", {
        "driver_obj": driver_obj,
        "bookings": bookings,
        "all_assigned_bookings": all_assigned_bookings,
        "total_assigned": total_assigned,
        "pending_count": pending_count,
        "active_count": active_count,
        "approved_count": approved_count,
        "rejected_count": rejected_count,
        "cancelled_count": cancelled_count,
        "approved_count": approved_count,
        "rejected_count": rejected_count,
        "status_filter": status_filter,
        "completed_count": completed_count,
        "cancelled_count": cancelled_count,
        "approved_count": approved_count,
        "rejected_count": rejected_count,
        "current_status_filter": status_filter,
        "search_query": q,
        "active_driver_ride": active_driver_ride,
    })


# Task 61: View aliases
fetch_driver_bookings = driver_bookings
assigned_driver_bookings = driver_bookings




def pending_bookings(request):
    """Task 62: Filter bookings with 'Pending' status."""
    driver_obj = None
    if request.session.get("user_id") and request.session.get("is_driver"):
        driver_obj = Driver.objects.filter(id=request.session["user_id"]).first()

    if driver_obj:
        all_assigned = Booking.objects.filter(taxi__driver=driver_obj).select_related('taxi', 'user')
        pending_list = all_assigned.filter(status__iexact='Pending').order_by('-created_at')
        total_assigned = all_assigned.count()
        pending_count = pending_list.count()
        active_count = all_assigned.filter(Q(status__iexact='Confirmed') | Q(status__iexact='Approved')).count()
        completed_count = all_assigned.filter(status__iexact='Completed').count()
        cancelled_count = all_assigned.filter(status__iexact='Cancelled').count()
    else:
        pending_list = Booking.objects.filter(status__iexact='Pending').select_related('taxi', 'user', 'taxi__driver').order_by('-created_at')
        total_assigned = pending_list.count()
        pending_count = total_assigned
        active_count = 0
        completed_count = 0
        cancelled_count = 0

    # Handle JSON API request
    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
        data = []
        for b in pending_list:
            data.append({
                'id': b.id,
                'taxi': b.taxi.number if b.taxi else '',
                'taxi_type': b.taxi.type if b.taxi else '',
                'user_name': b.user.name if b.user else '',
                'passenger_name': b.user.name if b.user else '',
                'passenger_phone': b.user.mobile if b.user else '',
                'source': b.taxi.source if b.taxi else '',
                'destination': b.taxi.destination if b.taxi else '',
                'price': str(b.taxi.price) if b.taxi else '0.00',
                'status': b.status,
                'date': b.date.strftime("%d %b %Y, %I:%M %p") if b.date else None,
            })
        return JsonResponse({
            'success': True,
            'status_filtered': 'Pending',
            'count': pending_list.count(),
            'bookings': data
        })

    return render(request, "pages/driver_bookings.html", {
        "driver_obj": driver_obj,
        "bookings": pending_list,
        "all_assigned_bookings": pending_list,
        "total_assigned": total_assigned,
        "pending_count": pending_count,
        "active_count": active_count,
        "approved_count": approved_count,
        "rejected_count": rejected_count,
        "cancelled_count": cancelled_count,
        "approved_count": approved_count,
        "rejected_count": rejected_count,
        "status_filter": status_filter,
        "completed_count": completed_count,
        "cancelled_count": cancelled_count,
        "approved_count": approved_count,
        "rejected_count": rejected_count,
        "current_status_filter": "pending",
        "search_query": "",
    })


# Task 62: Pending bookings view aliases
filter_pending_bookings = pending_bookings
driver_pending_bookings = pending_bookings



def accept_booking(request, booking_id):
    """Task 64 & Task 65: Accept booking view based on driver response (status -> Approved)."""
    booking = get_object_or_404(Booking.objects.select_related('taxi', 'taxi__driver'), id=booking_id)
    driver_obj = booking.taxi.driver if booking.taxi else None
    existing_active = _driver_active_ride(driver_obj, exclude_booking_id=booking.id)
    if existing_active:
        err_msg = f"Driver already has an active ride (#BK-{existing_active.id}). Complete or cancel it before accepting #BK-{booking.id}."
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
            return JsonResponse({'success': False, 'error': err_msg}, status=400)
        messages.error(request, err_msg)
        return redirect(request.META.get('HTTP_REFERER') or ('driver-bookings' if request.session.get('is_driver') else 'admin_bookings'))

    booking.update_status_based_on_driver_response('Approved')
    _sync_driver_availability(driver_obj)

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
        return JsonResponse({
            'success': True,
            'booking_id': booking.id,
            'status': booking.status,
            'message': f"Booking #{booking.id} accepted successfully."
        })

    messages.success(request, f"Booking #{booking.id} accepted successfully! Status updated to Approved.")
    referer = request.META.get('HTTP_REFERER')
    if referer:
        return redirect(referer)
    if request.session.get('is_driver'):
        return redirect('driver-bookings')
    return redirect('admin_bookings')


def reject_booking(request, booking_id):
    """Task 64 & Task 65: Reject booking view based on driver response (status -> Rejected)."""
    booking = get_object_or_404(Booking.objects.select_related('taxi', 'taxi__driver'), id=booking_id)
    booking.update_status_based_on_driver_response('Rejected')
    if booking.taxi and booking.taxi.driver:
        _sync_driver_availability(booking.taxi.driver)

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
        return JsonResponse({
            'success': True,
            'booking_id': booking.id,
            'status': booking.status,
            'message': f"Booking #{booking.id} rejected."
        })

    messages.warning(request, f"Booking #{booking.id} has been rejected.")
    referer = request.META.get('HTTP_REFERER')
    if referer:
        return redirect(referer)
    if request.session.get('is_driver'):
        return redirect('driver-bookings')
    return redirect('admin_bookings')



def update_booking_status_based_on_driver_response(request, booking_id=None):
    """Task 65: Update booking status based on driver response."""
    bid = booking_id or request.POST.get("booking_id") or request.GET.get("booking_id")
    driver_response = (
        request.POST.get("driver_response") or 
        request.POST.get("response") or 
        request.POST.get("action") or 
        request.POST.get("status") or
        request.GET.get("driver_response") or
        request.GET.get("response") or
        request.GET.get("action") or
        request.GET.get("status")
    )

    if not bid or not driver_response:
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
            return JsonResponse({'success': False, 'error': 'Missing booking_id or driver_response'}, status=400)
        messages.error(request, "Missing booking reference or driver response.")
        return redirect(request.META.get('HTTP_REFERER', 'driver-bookings'))

    booking = get_object_or_404(Booking, id=bid)
    booking.update_status_based_on_driver_response(driver_response)

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
        return JsonResponse({
            'success': True,
            'booking_id': booking.id,
            'driver_response': driver_response,
            'status': booking.status,
            'message': f"Booking #{booking.id} status updated to {booking.status} based on driver response."
        })

    messages.success(request, f"Booking #{booking.id} status updated to '{booking.status}' based on driver response ({driver_response}).")
    referer = request.META.get('HTTP_REFERER')
    if referer:
        return redirect(referer)
    if request.session.get('is_driver'):
        return redirect('driver-bookings')
    return redirect('admin_bookings')


# Task 65: View aliases
update_booking_status = update_booking_status_based_on_driver_response
driver_response_view = update_booking_status_based_on_driver_response
handle_driver_response_view = update_booking_status_based_on_driver_response



def approved_bookings(request):
    """Task 67: Allow filtering by status (Approved)."""
    driver_obj = None
    if request.session.get("user_id") and request.session.get("is_driver"):
        driver_obj = Driver.objects.filter(id=request.session["user_id"]).first()

    if driver_obj:
        all_assigned = Booking.objects.filter(taxi__driver=driver_obj).select_related('taxi', 'user')
        filtered_list = all_assigned.filter(Q(status__iexact='Approved') | Q(status__iexact='Confirmed')).order_by('-created_at')
        total_assigned = all_assigned.count()
        pending_count = all_assigned.filter(status__iexact='Pending').count()
        approved_count = filtered_list.count()
        rejected_count = all_assigned.filter(Q(status__iexact='Rejected') | Q(status__iexact='Cancelled')).count()
        completed_count = all_assigned.filter(status__iexact='Completed').count()
    else:
        filtered_list = Booking.get_approved_bookings()
        total_assigned = filtered_list.count()
        pending_count = 0
        approved_count = total_assigned
        rejected_count = 0
        completed_count = 0

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
        data = [
            {
                'id': b.id,
                'taxi': b.taxi.number if b.taxi else '',
                'user_name': b.user.name if b.user else '',
                'source': b.taxi.source if b.taxi else '',
                'destination': b.taxi.destination if b.taxi else '',
                'price': str(b.taxi.price) if b.taxi else '0.00',
                'status': b.status,
                'date': b.date.strftime("%d %b %Y, %I:%M %p") if b.date else None,
            }
            for b in filtered_list
        ]
        return JsonResponse({'success': True, 'status_filtered': 'Approved', 'count': filtered_list.count(), 'bookings': data})

    return render(request, "pages/driver_bookings.html", {
        "driver_obj": driver_obj,
        "bookings": filtered_list,
        "all_assigned_bookings": filtered_list,
        "total_assigned": total_assigned,
        "pending_count": pending_count,
        "active_count": approved_count,
        "approved_count": approved_count,
        "rejected_count": rejected_count,
        "completed_count": completed_count,
        "cancelled_count": rejected_count,
        "current_status_filter": "approved",
        "search_query": "",
    })


def rejected_bookings(request):
    """Task 67: Allow filtering by status (Rejected)."""
    driver_obj = None
    if request.session.get("user_id") and request.session.get("is_driver"):
        driver_obj = Driver.objects.filter(id=request.session["user_id"]).first()

    if driver_obj:
        all_assigned = Booking.objects.filter(taxi__driver=driver_obj).select_related('taxi', 'user')
        filtered_list = all_assigned.filter(Q(status__iexact='Rejected') | Q(status__iexact='Cancelled')).order_by('-created_at')
        total_assigned = all_assigned.count()
        pending_count = all_assigned.filter(status__iexact='Pending').count()
        approved_count = all_assigned.filter(Q(status__iexact='Approved') | Q(status__iexact='Confirmed')).count()
        rejected_count = filtered_list.count()
        completed_count = all_assigned.filter(status__iexact='Completed').count()
    else:
        filtered_list = Booking.get_rejected_bookings()
        total_assigned = filtered_list.count()
        pending_count = 0
        approved_count = 0
        rejected_count = total_assigned
        completed_count = 0

    if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
        data = [
            {
                'id': b.id,
                'taxi': b.taxi.number if b.taxi else '',
                'user_name': b.user.name if b.user else '',
                'source': b.taxi.source if b.taxi else '',
                'destination': b.taxi.destination if b.taxi else '',
                'price': str(b.taxi.price) if b.taxi else '0.00',
                'status': b.status,
                'date': b.date.strftime("%d %b %Y, %I:%M %p") if b.date else None,
            }
            for b in filtered_list
        ]
        return JsonResponse({'success': True, 'status_filtered': 'Rejected', 'count': filtered_list.count(), 'bookings': data})

    return render(request, "pages/driver_bookings.html", {
        "driver_obj": driver_obj,
        "bookings": filtered_list,
        "all_assigned_bookings": filtered_list,
        "total_assigned": total_assigned,
        "pending_count": pending_count,
        "active_count": approved_count,
        "approved_count": approved_count,
        "rejected_count": rejected_count,
        "completed_count": completed_count,
        "cancelled_count": rejected_count,
        "current_status_filter": "rejected",
        "search_query": "",
    })


def filter_bookings_by_status(request, status):
    """Task 67: Dynamic view to filter bookings by any status (Approved/Rejected/Pending)."""
    s = str(status).strip().lower()
    if s in ['approved', 'confirmed']:
        return approved_bookings(request)
    elif s in ['rejected', 'cancelled']:
        return rejected_bookings(request)
    elif s == 'pending':
        return pending_bookings(request)
    else:
        return driver_bookings(request)

# Task 67: Aliases
filter_approved_bookings = approved_bookings
filter_rejected_bookings = rejected_bookings

def driver_login(request):
    if request.session.get("user_id") and request.session.get("is_driver"):
        return redirect('driver-dashboard')
        
    context = {}
    
    if request.method == "POST":
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password', '').strip()
        
        context['email'] = email
        
        if not email or not password:
            context['error_message'] = "Please enter both email and password."
            return render(request, "pages/driver_login.html", context)
        
        driver_obj = Driver.objects.filter(email__iexact=email).first()
        
        if not driver_obj:
            context['error_message'] = "No driver account found with this email."
            return render(request, "pages/driver_login.html", context)
            
        if not driver_obj.is_active:
            context['error_message'] = "Your driver account is inactive. Please contact system administrator."
            return render(request, "pages/driver_login.html", context)
        
        if driver_obj.check_password(password):
            request.session["user_id"] = driver_obj.id
            request.session["driver_id"] = driver_obj.id
            request.session["user_name"] = driver_obj.name
            request.session["user_email"] = driver_obj.email
            request.session["is_driver"] = True
            
            messages.success(request, f"Welcome back, {driver_obj.name}! Driver login successful.")
            return redirect('driver-dashboard')
        else:
            context['error_message'] = "Incorrect password. Please try again."
            return render(request, "pages/driver_login.html", context)
            
    return render(request, "pages/driver_login.html", context)

def driver_logout(request):
    request.session.pop("user_id", None)
    request.session.pop("driver_id", None)
    request.session.pop("user_name", None)
    request.session.pop("user_email", None)
    request.session.pop("is_driver", None)
    messages.success(request, "Driver partner logged out successfully.")
    return redirect('driver-login')

def driver_register(request):
    if request.method == "POST":
        name = request.POST.get('name', '').strip()
        email = request.POST.get('email', '').strip().lower()
        license_number = request.POST.get('license_number', '').strip().upper()
        phone = request.POST.get('phone', '').strip()
        pws = request.POST.get("password", "").strip()
        cpws = request.POST.get('confirm_password', "").strip()
        vehicle_name = request.POST.get('vehicle_name', '').strip()

        form_data = {
            "name": name,
            "email": email,
            "license_number": license_number,
            "phone": phone,
            "vehicle_name": vehicle_name,
        }

        if not name or not email or not license_number or not phone or not pws or not cpws:
            return render(request, "pages/driver_register.html", {
                'error_message': "All required fields must be filled out.",
                "form_data": form_data
            })

        if pws != cpws:
            return render(request, 'pages/driver_register.html', {
                'error_message': 'Passwords do not match. Please try again.',
                'form_data': form_data
            })

        if len(pws) < 6:
            return render(request, 'pages/driver_register.html', {
                'error_message': 'Password must be at least 6 characters long.',
                'form_data': form_data
            })

        if Driver.objects.filter(email__iexact=email).exists():
            error_message = f'Email "{email}" is already registered with a driver account.'
        elif Driver.objects.filter(license_number__iexact=license_number).exists():
            error_message = f'License number "{license_number}" is already registered.'
        elif Driver.objects.filter(mobile=phone).exists():
            error_message = f'Phone number "{phone}" is already registered.'
        else:
            error_message = None

        if error_message:
            return render(request, 'pages/driver_register.html', {
                'error_message': error_message,
                'form_data': form_data
            })

        # Generate OTP code & store pending registration in session
        otp_code = generate_user_otp()
        request.session['pending_driver_reg'] = {
            "name": name,
            "email": email,
            "license_number": license_number,
            "phone": phone,
            "password": pws,
            "vehicle_name": vehicle_name if vehicle_name else "Toyota Camry Hybrid",
        }
        request.session['driver_reg_otp'] = otp_code
        request.session['driver_reg_email'] = email

        # Dispatch OTP via console email backend
        send_driver_otp_email(email, otp_code, name)
        print(f"Driver Registration OTP [{otp_code}] generated & emailed to console for {email}")

        return render(request, 'pages/driver_verify_otp.html', {
            'success_message': f'Driver registration OTP generated and emailed to "{email}". Check your console output.',
            'email': email
        })

    return render(request, 'pages/driver_register.html')

def driver_verify_otp(request):
    pending_reg = request.session.get('pending_driver_reg')
    expected_otp = request.session.get('driver_reg_otp')
    email = request.session.get('driver_reg_email')

    if not pending_reg or not expected_otp:
        return render(request, 'pages/driver_register.html', {
            'error_message': 'Session expired or invalid registration request. Please register again.'
        })

    if request.method == 'POST':
        otp_entered = request.POST.get('otp', '').strip()

        if not otp_entered or len(otp_entered) != 6 or not otp_entered.isdigit():
            return render(request, 'pages/driver_verify_otp.html', {
                'error_message': 'Please enter a valid 6-digit numeric OTP code.',
                'email': email
            })

        if otp_entered != expected_otp:
            return render(request, 'pages/driver_verify_otp.html', {
                'error_message': 'Invalid 6-digit OTP code. Please check your console terminal and try again.',
                'email': email
            })

        # OTP verified successfully -> Create & Save Driver in Database
        new_driver = Driver.objects.create(
            name=pending_reg['name'],
            email=pending_reg['email'],
            license_number=pending_reg['license_number'],
            mobile=pending_reg['phone'],
            vehicle_name=pending_reg.get('vehicle_name', 'Toyota Camry Hybrid'),
            status="OFFLINE",
            is_active=False
        )
        new_driver.set_password(pending_reg['password'])
        new_driver.save()

        # Clear pending registration session keys
        request.session.pop('pending_driver_reg', None)
        request.session.pop('driver_reg_otp', None)
        request.session.pop('driver_reg_email', None)

        return render(request, 'pages/driver_login.html', {
            'success_message': f'Driver account for "{new_driver.name}" verified and registered successfully! You can now sign in.',
            'email': new_driver.email
        })

    return render(request, 'pages/driver_verify_otp.html', {
        'email': email
    })

def driver_resend_otp(request):
    pending_reg = request.session.get('pending_driver_reg')
    if not pending_reg:
        return render(request, 'pages/driver_register.html', {
            'error_message': 'Registration session expired. Please register again.'
        })

    new_otp = generate_user_otp()
    request.session['driver_reg_otp'] = new_otp
    email = pending_reg['email']

    send_driver_otp_email(email, new_otp, pending_reg['name'])
    print(f"Resent Driver Registration OTP [{new_otp}] to console for {email}")

    return render(request, 'pages/driver_verify_otp.html', {
        'success_message': f'A new OTP code has been dispatched to your console email backend for "{email}".',
        'email': email
    })


import random

def generate_user_otp():
    """Generate a 6-digit numeric OTP code."""
    return f"{random.randint(0, 999999):06d}"

def send_driver_otp_email(recipient_email, otp_code, recipient_name="Partner"):
    """Send generated OTP to driver/user using Django email backend (Console backend)."""
    subject = "CabZy Account - Password Reset OTP Code"
    message = (
        f"Hello {recipient_name},\n\n"
        f"Your One-Time Password (OTP) for resetting your account password is: {otp_code}\n\n"
        f"This OTP code is required to verify your identity. Please do not disclose it to anyone.\n\n"
        f"Best regards,\n"
        f"CabZy Security Team"
    )
    from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'no-reply@cabzy.com')
    send_mail(
        subject=subject,
        message=message,
        from_email=from_email,
        recipient_list=[recipient_email],
        fail_silently=False
    )

def user_forgot_password(request):
    if request.method == 'POST':
        email = request.POST.get('email', '').strip().lower()

        if not email:
            return render(request, 'pages/forgot_password.html', {
                'error_message': 'Please enter a valid email address.',
                'email': email
            })

        user = User.objects.filter(email__iexact=email, is_active=True).first()
        driver = None
        if not user:
            driver = Driver.objects.filter(email__iexact=email, is_active=True).first()

        account = user or driver

        if account:
            otp_code = generate_user_otp()
            request.session['user_reset_otp'] = otp_code
            request.session['user_reset_email'] = email
            
            # Send OTP email via console backend
            send_driver_otp_email(account.email, otp_code, account.name)
            
            print(f"Generated & Emailed OTP [{otp_code}] to {account.email}")
            return render(request, 'pages/verify_otp.html', {
                'success_message': f'Password reset OTP code generated and emailed to "{email}". Check your console terminal.',
                'email': email
            })
        else:
            return render(request, 'pages/forgot_password.html', {
                'error_message': f'No registered account found with email address "{email}".',
                'email': email
            })

    return render(request, 'pages/forgot_password.html')

def user_verify_otp(request):
    reset_email = request.session.get('user_reset_email')
    expected_otp = request.session.get('user_reset_otp')

    if request.method == 'POST':
        otp_entered = request.POST.get('otp', '').strip()

        if not reset_email or not expected_otp:
            return render(request, 'pages/forgot_password.html', {
                'error_message': 'Session expired. Please request a new password reset OTP.'
            })

        if not otp_entered or len(otp_entered) != 6 or not otp_entered.isdigit():
            return render(request, 'pages/verify_otp.html', {
                'error_message': 'Please enter a valid 6-digit numeric OTP code.',
                'email': reset_email
            })

        if otp_entered != expected_otp:
            return render(request, 'pages/verify_otp.html', {
                'error_message': 'Invalid 6-digit OTP code. Please check and try again.',
                'email': reset_email
            })

        request.session['user_otp_verified'] = True

        return render(request, 'pages/reset_password.html', {
            'success_message': 'OTP verified successfully! Please enter your new password below.',
            'email': reset_email
        })

    return render(request, 'pages/verify_otp.html', {
        'email': reset_email
    })

def user_reset_password(request):
    reset_email = request.session.get('user_reset_email')
    otp_verified = request.session.get('user_otp_verified')

    if not reset_email or not otp_verified:
        return render(request, 'pages/forgot_password.html', {
            'error_message': 'Unauthorized request or session expired. Please verify OTP first.'
        })

    if request.method == 'POST':
        new_password = request.POST.get('new_password', '').strip()
        confirm_password = request.POST.get('confirm_password', '').strip()

        if not new_password or not confirm_password:
            return render(request, 'pages/reset_password.html', {
                'error_message': 'Please fill out both password fields.',
                'email': reset_email
            })

        if len(new_password) < 6:
            return render(request, 'pages/reset_password.html', {
                'error_message': 'Password must be at least 6 characters long.',
                'email': reset_email
            })

        if new_password != confirm_password:
            return render(request, 'pages/reset_password.html', {
                'error_message': 'New passwords do not match. Please try again.',
                'email': reset_email
            })

        user = User.objects.filter(email__iexact=reset_email, is_active=True).first()
        if not user:
            user = Driver.objects.filter(email__iexact=reset_email, is_active=True).first()

        if user:
            user.set_password(new_password)
            user.save()

            request.session.pop('user_reset_email', None)
            request.session.pop('user_reset_otp', None)
            request.session.pop('user_otp_verified', None)

            return render(request, 'pages/login.html', {
                'success_message': f'Password for "{user.name}" reset successfully! Please log in with your new password.',
                'email': user.email
            })
        else:
            return render(request, 'pages/forgot_password.html', {
                'error_message': 'Account not found. Please try again.'
            })

    return render(request, 'pages/reset_password.html', {
        'email': reset_email
    })




# ==============================================================================
# REAL-TIME RIDE DISPATCH, OTP VERIFICATION & PAYMENT FLOW
# ==============================================================================

def request_ride(request):
    """Creates a real-time ride booking from search results."""
    if not request.session.get("user_id"):
        return JsonResponse({"success": False, "error": "Unauthorized access"}, status=401)
    
    if request.method == "POST":
        user_id = request.session.get("user_id")
        user_obj = get_object_or_404(User, id=user_id)
        taxi_id = request.POST.get("taxi_id")
        source = request.POST.get("source", "").strip() or request.POST.get("pickup", "").strip() or "Pickup Location"
        destination = request.POST.get("destination", "").strip() or request.POST.get("drop", "").strip() or request.POST.get("dropoff", "").strip() or "Drop-off Location"
        fare_raw = request.POST.get("fare")
        distance_raw = request.POST.get("distance")

        taxi_obj = get_object_or_404(Taxi.objects.select_related('driver'), id=taxi_id)

        # Ensure rider only has one ongoing ride at a time
        existing_rider_active = Booking.objects.filter(
            user=user_obj,
            status__in=ONGOING_RIDER_STATUSES,
        ).order_by('-created_at', '-id').first()
        if existing_rider_active:
            err_msg = f"You already have an active ride (#BK-{existing_rider_active.id}). Please complete or cancel it before booking another ride."
            if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
                return JsonResponse({"success": False, "error": err_msg}, status=400)
            messages.warning(request, err_msg)
            return redirect('user-dashboard')
        
        try:
            fare = Decimal(str(fare_raw)) if fare_raw else taxi_obj.price
        except Exception:
            fare = taxi_obj.price

        try:
            distance = Decimal(str(distance_raw)) if distance_raw else Decimal('7.5')
        except Exception:
            distance = Decimal('7.5')

        # 4-digit Ride PIN for passenger verification
        ride_pin = f"{(user_obj.id * 31 + int(timezone.now().timestamp())) % 9000 + 1000}"

        booking = Booking.objects.create(
            user=user_obj,
            taxi=taxi_obj,
            date=timezone.now(),
            status='Pending',
            otp=ride_pin,
            pickup_location=source,
            drop_location=destination,
            distance_km=distance,
            fare_amount=fare,
            payment_method='Pending',
            payment_status='Pending',
        )

        request.session['latest_booking_id'] = booking.id

        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
            return JsonResponse({
                "success": True,
                "booking_id": booking.id,
                "status": booking.status,
                "otp": booking.get_otp(),
                "driver_name": taxi_obj.driver.name if taxi_obj.driver else "Driver",
                "driver_mobile": taxi_obj.driver.mobile if taxi_obj.driver else "",
                "taxi_number": taxi_obj.number,
                "vehicle_name": (taxi_obj.driver.vehicle_name if taxi_obj.driver else '') or taxi_obj.get_type_display(),
                "fare": str(booking.get_fare()),
                "pickup": booking.get_pickup(),
                "destination": booking.get_destination(),
                "distance": str(booking.distance_km),
            })
        
        messages.success(request, f"Ride #BK-{booking.id} requested! Driver {taxi_obj.driver.name} has been notified.")
        return redirect('user-dashboard')

    return redirect('user-dashboard')


def get_booking_status(request, booking_id):
    """Real-time AJAX status check endpoint for live ride tracker."""
    booking = get_object_or_404(Booking.objects.select_related('taxi', 'taxi__driver', 'user'), id=booking_id)
    return JsonResponse({
        "success": True,
        "booking_id": booking.id,
        "status": booking.status,
        "is_pending": booking.status.lower() == 'pending',
        "is_approved": booking.status.lower() in ['approved', 'confirmed'],
        "is_picked_up": booking.status.lower() in ['picked up', 'on trip'],
        "is_dropped_off": booking.status.lower() in ['dropped off', 'awaiting payment'],
        "is_completed": booking.status.lower() == 'completed',
        "is_cancelled": booking.status.lower() in ['cancelled', 'rejected'],
        "otp": booking.get_otp(),
        "driver_name": booking.taxi.driver.name if booking.taxi and booking.taxi.driver else "Driver",
        "driver_mobile": booking.taxi.driver.mobile if booking.taxi and booking.taxi.driver else "",
        "taxi_number": booking.taxi.number if booking.taxi else "",
        "vehicle_name": (booking.taxi.driver.vehicle_name if booking.taxi and booking.taxi.driver else '') or (booking.taxi.get_type_display() if booking.taxi else "Cab"),
        "pickup": booking.get_pickup(),
        "destination": booking.get_destination(),
        "fare": str(booking.get_fare()),
        "payment_method": booking.payment_method or "Pending",
        "payment_status": booking.payment_status or "Pending",
        "payment_id": booking.payment_id or "",
    })


def driver_verify_ride_otp(request, booking_id):
    """Driver enters passenger's 4-digit OTP to confirm pickup and start trip."""
    booking = get_object_or_404(Booking.objects.select_related('taxi', 'taxi__driver', 'user'), id=booking_id)
    if request.method == "POST":
        raw_otp = request.POST.get("otp", "").strip()
        digits_only = "".join(ch for ch in raw_otp if ch.isdigit())
        entered_otp = digits_only or raw_otp
        if booking.verify_otp(entered_otp):
            msg = f"OTP verified successfully for #BK-{booking.id}! Passenger {booking.user.name} picked up. Ride in progress to {booking.get_destination()}."
            messages.success(request, msg)
            if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
                return JsonResponse({"success": True, "message": msg, "status": booking.status})
        else:
            msg = f"Invalid OTP entered ({raw_otp}) for #BK-{booking.id} ({booking.user.name}). Please ask passenger for their 4-digit Ride PIN."
            messages.error(request, msg)
            if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
                return JsonResponse({"success": False, "message": msg}, status=400)
    
    return redirect(request.META.get('HTTP_REFERER') or 'driver-dashboard')


def driver_drop_off_ride(request, booking_id):
    """Driver marks destination reached and completes drop-off."""
    booking = get_object_or_404(Booking, id=booking_id)
    if request.method == "POST":
        booking.drop_off()
        msg = f"Drop-off confirmed at {booking.get_destination()}! Passenger has been prompted for payment."
        messages.success(request, msg)
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
            return JsonResponse({"success": True, "message": msg, "status": booking.status})
    return redirect(request.META.get('HTTP_REFERER') or 'driver-dashboard')


def create_razorpay_order(request, booking_id):
    """Creates a live Razorpay Test Mode order via Razorpay Orders API."""
    if request.method != "POST":
        return JsonResponse({"success": False, "error": "POST required"}, status=405)

    booking = get_object_or_404(Booking.objects.select_related('user', 'taxi', 'taxi__driver'), id=booking_id)
    key_id = getattr(settings, 'RAZORPAY_KEY_ID', '').strip()
    key_secret = getattr(settings, 'RAZORPAY_KEY_SECRET', '').strip()
    if not key_id or not key_secret:
        return JsonResponse({"success": False, "error": "Razorpay keys are not configured."}, status=500)

    fare_decimal = Decimal(str(booking.get_fare() or '1.00'))
    amount_paise = max(100, int(round(fare_decimal * 100)))
    receipt_id = f"receipt_bk_{booking.id}_{int(timezone.now().timestamp())}"

    payload = json.dumps({
        "amount": amount_paise,
        "currency": "INR",
        "receipt": receipt_id,
        "notes": {
            "booking_id": str(booking.id),
            "passenger": booking.user.name if booking.user else "Passenger",
        },
    }).encode("utf-8")

    auth_token = base64.b64encode(f"{key_id}:{key_secret}".encode("utf-8")).decode("utf-8")
    req = urllib.request.Request(
        "https://api.razorpay.com/v1/orders",
        data=payload,
        headers={
            "Authorization": f"Basic {auth_token}",
            "Content-Type": "application/json",
            "User-Agent": "CabZy-Django/1.0",
        },
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            order_data = json.loads(resp.read().decode("utf-8"))
        return JsonResponse({
            "success": True,
            "key_id": key_id,
            "order_id": order_data.get("id"),
            "amount": order_data.get("amount", amount_paise),
            "currency": order_data.get("currency", "INR"),
            "booking_id": booking.id,
            "fare": str(fare_decimal),
            "customer_name": booking.user.name if booking.user else "CabZy Passenger",
            "customer_email": booking.user.email if booking.user else "passenger@cabzy.in",
            "customer_mobile": booking.user.mobile if booking.user else "9876543210",
        })
    except urllib.error.HTTPError as http_err:
        err_body = http_err.read().decode("utf-8", errors="ignore")
        return JsonResponse({"success": False, "error": f"Razorpay API error: {err_body}"}, status=502)
    except Exception as exc:
        return JsonResponse({"success": False, "error": f"Unable to create Razorpay order: {str(exc)}"}, status=500)


def process_booking_payment(request, booking_id):
    """Processes Cash on Delivery (COD) or live Razorpay Test Mode payment with HMAC verification."""
    booking = get_object_or_404(Booking.objects.select_related('taxi', 'taxi__driver', 'user'), id=booking_id)
    if request.method == "POST":
        method = request.POST.get("payment_method", "Cash on Delivery").strip()
        payment_id = request.POST.get("payment_id", "").strip()
        razorpay_order_id = request.POST.get("razorpay_order_id", "").strip()
        razorpay_payment_id = request.POST.get("razorpay_payment_id", "").strip()
        razorpay_signature = request.POST.get("razorpay_signature", "").strip()

        if razorpay_order_id and razorpay_payment_id and razorpay_signature:
            key_secret = getattr(settings, 'RAZORPAY_KEY_SECRET', '').strip()
            expected_sig = hmac.new(
                key_secret.encode("utf-8"),
                f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8"),
                hashlib.sha256,
            ).hexdigest()
            if not hmac.compare_digest(expected_sig, razorpay_signature):
                return JsonResponse({"success": False, "error": "Razorpay payment signature verification failed."}, status=400)
            payment_id = razorpay_payment_id
            clean_method = "Online (Razorpay Test)"
        elif "online" in method.lower() or "razorpay" in method.lower() or "rupee" in method.lower():
            if not payment_id:
                payment_id = f"pay_rzp_demo_{int(timezone.now().timestamp())}_{booking.id}"
            clean_method = "Online (Razorpay Test)"
        else:
            clean_method = "Cash on Delivery (COD)"
            if not payment_id:
                payment_id = f"cash_rec_{int(timezone.now().timestamp())}_{booking.id}"

        booking.process_payment(clean_method, payment_id)
        if booking.taxi and booking.taxi.driver:
            _sync_driver_availability(booking.taxi.driver)

        msg = f"Payment of Rs. {booking.get_fare()} confirmed via {clean_method}! Reference: {payment_id}."
        messages.success(request, msg)

        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
            return JsonResponse({
                "success": True,
                "message": msg,
                "booking_id": booking.id,
                "status": booking.status,
                "payment_method": booking.payment_method,
                "payment_status": booking.payment_status,
                "payment_id": booking.payment_id,
                "fare": str(booking.get_fare()),
            })
        
        return redirect('booking-confirmation', booking_id=booking.id)

    return redirect('user-dashboard')


def simulate_ride_step(request, booking_id):
    """Dev/testing helper to trigger accept, pickup, dropoff steps in real-time."""
    booking = get_object_or_404(Booking.objects.select_related('taxi', 'taxi__driver'), id=booking_id)
    if request.method == "POST":
        step = request.POST.get("step", "").lower()
        if step in ["accept", "approve"]:
            booking.accept()
            msg = f"Driver {booking.taxi.driver.name if booking.taxi and booking.taxi.driver else 'Partner'} accepted ride #BK-{booking.id}!"
        elif step in ["pickup", "start"]:
            booking.verify_otp(booking.get_otp())
            msg = f"OTP verified ({booking.get_otp()})! Passenger picked up."
        elif step in ["dropoff", "complete_trip"]:
            booking.drop_off()
            msg = f"Passenger dropped off at {booking.get_destination()}! Awaiting payment."
        else:
            msg = "Unknown simulation step"
        
        return JsonResponse({"success": True, "message": msg, "status": booking.status})
    return JsonResponse({"success": False, "error": "POST required"})


def payments_view(request):
    """Dedicated payments transactions page showing all payment options, receipts, and settlement history."""
    user_id = request.session.get("user_id")
    admin_id = request.session.get("admin_user_id")
    is_driver = request.session.get("is_driver")
    driver_id = request.session.get("driver_id")

    if not user_id and not admin_id and not is_driver:
        return redirect('user_login')

    # Queryset according to user role
    if admin_id or request.session.get("is_admin"):
        base_qs = Booking.objects.select_related('user', 'taxi', 'taxi__driver').all().order_by('-created_at', '-id')
        role_view = 'admin'
    elif is_driver:
        base_qs = Booking.objects.select_related('user', 'taxi', 'taxi__driver').filter(taxi__driver_id=driver_id).order_by('-created_at', '-id')
        role_view = 'driver'
    else:
        user_obj = get_object_or_404(User, id=user_id)
        base_qs = Booking.objects.select_related('user', 'taxi', 'taxi__driver').filter(user=user_obj).order_by('-created_at', '-id')
        role_view = 'user'

    method_filter = (request.GET.get('method') or '').strip().lower()
    q = (request.GET.get('q') or '').strip()

    filtered_qs = base_qs
    if method_filter:
        if method_filter == 'online':
            filtered_qs = filtered_qs.filter(Q(payment_method__icontains='online') | Q(payment_method__icontains='razorpay'))
        elif method_filter == 'cod':
            filtered_qs = filtered_qs.filter(Q(payment_method__icontains='cash') | Q(payment_method__icontains='cod') | Q(payment_method__icontains='delivery'))
        elif method_filter == 'paid':
            filtered_qs = filtered_qs.filter(Q(payment_status__iexact='paid') | Q(payment_status__iexact='completed') | Q(status__iexact='completed'))
        elif method_filter == 'pending':
            filtered_qs = filtered_qs.filter(Q(payment_status__iexact='pending') | Q(status__iexact='dropped off') | Q(status__iexact='awaiting payment'))

    if q:
        filtered_qs = filtered_qs.filter(
            Q(payment_id__icontains=q) |
            Q(id__icontains=q) |
            Q(user__name__icontains=q) |
            Q(user__mobile__icontains=q) |
            Q(taxi__driver__name__icontains=q) |
            Q(taxi__number__icontains=q) |
            Q(pickup_location__icontains=q) |
            Q(drop_location__icontains=q) |
            Q(payment_method__icontains=q)
        )

    # Aggregations for top stats cards
    all_list = list(base_qs)
    total_volume = sum([b.get_fare() for b in all_list])
    paid_bookings = [b for b in all_list if (b.payment_status or '').lower() in ['paid', 'completed'] or b.status.lower() == 'completed']
    paid_volume = sum([b.get_fare() for b in paid_bookings])
    paid_count = len(paid_bookings)

    pending_bookings = [b for b in all_list if (b.payment_status or '').lower() == 'pending' or b.status.lower() in ['dropped off', 'awaiting payment', 'pending']]
    pending_volume = sum([b.get_fare() for b in pending_bookings])
    pending_count = len(pending_bookings)

    online_count = len([b for b in all_list if 'online' in (b.payment_method or '').lower() or 'razorpay' in (b.payment_method or '').lower()])
    cod_count = len([b for b in all_list if 'cash' in (b.payment_method or '').lower() or 'cod' in (b.payment_method or '').lower()])

    total_count = len(all_list)
    total_matches = filtered_qs.count()
    unpaid_mode_count = max(0, total_count - online_count - cod_count)
    paid_rate = round((paid_count / total_count) * 100, 1) if total_count > 0 else 0
    avg_fare = round(float(total_volume) / total_count, 2) if total_count > 0 else 0.0

    # 7-day daily payment volume analytics
    today = timezone.localdate()
    chart_labels = []
    chart_paid = []
    chart_pending = []
    paid_ids = {b.id for b in paid_bookings}
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        day_all = [b for b in all_list if timezone.localtime(b.date).date() == day]
        chart_labels.append(day.strftime("%d %b"))
        chart_paid.append(round(sum(float(b.get_fare()) for b in day_all if b.id in paid_ids), 2))
        chart_pending.append(round(sum(float(b.get_fare()) for b in day_all if b.id not in paid_ids and b.status.lower() not in ['cancelled', 'rejected']), 2))

    # Pagination: 8 per page
    paginator = Paginator(filtered_qs, 8)
    page_number = request.GET.get('page', 1)
    try:
        page_obj = paginator.page(page_number)
    except PageNotAnInteger:
        page_obj = paginator.page(1)
    except EmptyPage:
        page_obj = paginator.page(paginator.num_pages)

    return render(request, "pages/payments.html", {
        "transactions": page_obj,
        "page_obj": page_obj,
        "paginator": paginator,
        "total_volume": round(total_volume, 2),
        "paid_volume": round(paid_volume, 2),
        "pending_volume": round(pending_volume, 2),
        "total_count": total_count,
        "total_matches": total_matches,
        "paid_count": paid_count,
        "pending_count": pending_count,
        "online_count": online_count,
        "cod_count": cod_count,
        "paid_rate": paid_rate,
        "avg_fare": avg_fare,
        "chart_labels_json": json.dumps(chart_labels),
        "chart_paid_json": json.dumps(chart_paid),
        "chart_pending_json": json.dumps(chart_pending),
        "mode_counts_json": json.dumps([online_count, cod_count, unpaid_mode_count]),
        "current_method": method_filter,
        "search_query": q,
        "role_view": role_view,
        "is_admin_mode": role_view == 'admin',
        "admin_full_name": request.session.get('admin_full_name', 'Administrator'),
    })


def driver_payments(request):
    """Dedicated Driver Payments page with daily earnings graph, paginated plain table, and receipt generator."""
    if not request.session.get("user_id") or not request.session.get("is_driver"):
        return render(request, "pages/login.html", {
            "error_message": "Unauthorized access. Driver sign in required.",
        })

    driver_obj = get_object_or_404(Driver, id=request.session["user_id"])
    base_qs = Booking.objects.filter(taxi__driver=driver_obj).select_related('user', 'taxi').order_by('-created_at', '-id')

    status_filter = (request.GET.get('status') or '').strip().lower()
    q = (request.GET.get('q') or '').strip()

    txns_qs = base_qs
    if status_filter == 'paid':
        txns_qs = txns_qs.filter(Q(payment_status__iexact='paid') | Q(payment_status__iexact='completed') | Q(status__iexact='completed'))
    elif status_filter == 'pending':
        txns_qs = txns_qs.filter(Q(payment_status__iexact='pending') | Q(status__iexact='dropped off') | Q(status__iexact='awaiting payment'))
    elif status_filter == 'online':
        txns_qs = txns_qs.filter(Q(payment_method__icontains='online') | Q(payment_method__icontains='razorpay'))
    elif status_filter == 'cod':
        txns_qs = txns_qs.filter(Q(payment_method__icontains='cash') | Q(payment_method__icontains='cod'))

    if q:
        txns_qs = txns_qs.filter(
            Q(id__icontains=q) |
            Q(payment_id__icontains=q) |
            Q(user__name__icontains=q) |
            Q(taxi__number__icontains=q) |
            Q(pickup_location__icontains=q) |
            Q(drop_location__icontains=q)
        )

    all_list = list(base_qs)
    paid_list = [b for b in all_list if (b.payment_status or '').lower() in ['paid', 'completed'] or b.status.lower() == 'completed']
    pending_list = [b for b in all_list if b not in paid_list and b.status.lower() not in ['cancelled', 'rejected']]
    total_earned = sum(b.get_fare() for b in paid_list)
    pending_amount = sum(b.get_fare() for b in pending_list)
    online_count = sum(1 for b in all_list if 'online' in (b.payment_method or '').lower() or 'razorpay' in (b.payment_method or '').lower())
    cod_count = sum(1 for b in all_list if 'cash' in (b.payment_method or '').lower() or 'cod' in (b.payment_method or '').lower())

    # 7-day daily payment received chart
    today = timezone.localdate()
    chart_labels = []
    chart_amounts = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        day_total = sum(float(b.get_fare()) for b in paid_list if timezone.localtime(b.date).date() == day)
        chart_labels.append(day.strftime("%d %b"))
        chart_amounts.append(round(day_total, 2))

    paginator = Paginator(txns_qs, 8)
    page_number = request.GET.get('page', 1)
    try:
        page_obj = paginator.page(page_number)
    except PageNotAnInteger:
        page_obj = paginator.page(1)
    except EmptyPage:
        page_obj = paginator.page(paginator.num_pages)

    return render(request, "pages/driver_payments.html", {
        "driver_obj": driver_obj,
        "transactions": page_obj,
        "page_obj": page_obj,
        "paginator": paginator,
        "total_matches": txns_qs.count(),
        "total_earned": round(total_earned, 2),
        "pending_amount": round(pending_amount, 2),
        "paid_count": len(paid_list),
        "pending_count": len(pending_list),
        "online_count": online_count,
        "cod_count": cod_count,
        "current_status": status_filter,
        "search_query": q,
        "chart_labels_json": json.dumps(chart_labels),
        "chart_amounts_json": json.dumps(chart_amounts),
    })


def submit_ride_review(request, booking_id):
    """Real-time rider rating & review submission for a completed ride."""
    if not request.session.get("user_id") or request.session.get("is_driver"):
        if request.headers.get('x-requested-with') == 'XMLHttpRequest':
            return JsonResponse({"success": False, "error": "Rider sign in required."}, status=401)
        return redirect('user_login')

    user_obj = get_object_or_404(User, id=request.session["user_id"])
    booking = get_object_or_404(Booking.objects.select_related('taxi', 'taxi__driver'), id=booking_id, user=user_obj)

    if request.method == "POST":
        try:
            rating = int(request.POST.get("rating", 5))
        except (ValueError, TypeError):
            rating = 5
        rating = max(1, min(5, rating))
        comment = (request.POST.get("comment") or "").strip()

        driver_obj = booking.taxi.driver if booking.taxi else None
        if not driver_obj:
            return JsonResponse({"success": False, "error": "Driver not found for this booking."}, status=400)

        review, _ = DriverReview.objects.update_or_create(
            booking=booking,
            defaults={
                "driver": driver_obj,
                "user": user_obj,
                "rating": rating,
                "comment": comment,
            },
        )
        msg = f"Thank you! Your {rating}-star review for {driver_obj.name} has been posted."
        messages.success(request, msg)
        if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
            return JsonResponse({
                "success": True,
                "message": msg,
                "rating": review.rating,
                "comment": review.comment,
                "driver_name": driver_obj.name,
            })

    return redirect(request.META.get('HTTP_REFERER') or 'booking-confirmation', booking_id=booking.id)


def driver_live_updates(request):
    """Real-time JSON polling endpoint for driver notifications, active pickup route, and live charts."""
    if not request.session.get("user_id") or not request.session.get("is_driver"):
        return JsonResponse({"success": False, "error": "Unauthorized"}, status=401)

    driver_obj = get_object_or_404(Driver, id=request.session["user_id"])
    assigned_bookings = _order_driver_bookings_active_first(
        Booking.objects.filter(taxi__driver=driver_obj).select_related('taxi', 'user')
    )
    active_ride = _driver_active_ride(driver_obj)
    pending_qs = assigned_bookings.filter(status__iexact='Pending')
    pending_list = list(pending_qs[:10])

    pending_count = pending_qs.count()
    active_count = assigned_bookings.filter(Q(status__iexact='Confirmed') | Q(status__iexact='Approved')).count()
    completed_qs = assigned_bookings.filter(status__iexact='Completed')
    completed_count = completed_qs.count()
    rejected_count = assigned_bookings.filter(Q(status__iexact='Rejected') | Q(status__iexact='Cancelled')).count()

    today = timezone.localdate()
    chart_labels = []
    chart_earnings = []
    chart_rides = []
    for offset in range(6, -1, -1):
        day = today - timedelta(days=offset)
        day_bookings = [b for b in completed_qs if timezone.localtime(b.date).date() == day]
        chart_labels.append(day.strftime("%d %b"))
        chart_earnings.append(round(sum(float(b.get_fare()) for b in day_bookings), 2))
        chart_rides.append(len(day_bookings))

    return JsonResponse({
        "success": True,
        "driver_status": driver_obj.status,
        "pending_count": pending_count,
        "pending_requests": [
            {
                "id": b.id,
                "user_name": b.user.name if b.user else "Passenger",
                "pickup": b.get_pickup(),
                "destination": b.get_destination(),
                "fare": str(b.get_fare()),
            }
            for b in pending_list
        ],
        "active_ride": {
            "id": active_ride.id,
            "status": active_ride.status,
            "user_name": active_ride.user.name if active_ride.user else "Passenger",
            "pickup": active_ride.get_pickup(),
            "destination": active_ride.get_destination(),
            "fare": str(active_ride.get_fare()),
            "distance_km": str(active_ride.distance_km),
        } if active_ride else None,
        "status_counts": [pending_count, active_count, completed_count, rejected_count],
        "chart_labels": chart_labels,
        "chart_earnings": chart_earnings,
        "chart_rides": chart_rides,
    })
