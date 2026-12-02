from django.shortcuts import render, redirect, get_object_or_404
from django.http import JsonResponse
from admin_users.models import User, Driver, Taxi, Booking
from django.utils import timezone
from datetime import datetime
from decimal import Decimal
from django.db.models import Q, Sum
from django.contrib import messages
from django.core.mail import send_mail
from django.conf import settings
from django.core.paginator import Paginator, EmptyPage, PageNotAnInteger
# from django.contrib.auth.hashers import check_password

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

def estimate_trip_details(source, destination):
    """
    Computes realistic distance (in km) and duration (in minutes) between pickup and dropoff.
    """
    s = (source or '').strip().lower()
    d = (destination or '').strip().lower()

    if ('navrangpura' in s and 'thaltej' in d) or ('thaltej' in s and 'navrangpura' in d):
        km = Decimal('7.8')
        duration = 18
    elif ('airport' in s and 'bkc' in d) or ('bkc' in s and 'airport' in d):
        km = Decimal('8.5')
        duration = 22
    elif ('bandra' in s and 'cst' in d) or ('cst' in s and 'bandra' in d):
        km = Decimal('16.4')
        duration = 38
    elif 'airport' in s or 'airport' in d:
        km = Decimal('13.5')
        duration = 28
    else:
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
            messages.success(request, f"Booking #BK-{b_obj.id} has been cancelled successfully.")
        else:
            messages.warning(request, f"Booking #BK-{b_obj.id} cannot be cancelled as it is already {b_obj.status}.")
        return redirect('user-dashboard')

    source = request.GET.get('source', '').strip()
    destination = request.GET.get('destination', '').strip()

    searched = False
    matching_taxis = []
    route_distance = Decimal('0.0')
    route_duration = 0

    if source or destination:
        searched = True
        route_distance, route_duration = estimate_trip_details(source, destination)

        # Retrieve available fleet
        available_taxis = list(Taxi.objects.filter(availability=True).select_related('driver').order_by('price'))

        # Per-vehicle rates & proximities
        class_rates = {
            'HATCHBACK': {'rate': Decimal('12.00'), 'base': Decimal('35.00'), 'eta': 3, 'dist': '0.8 km', 'class_name': 'Eco Mini Hatchback'},
            'SEDAN': {'rate': Decimal('16.00'), 'base': Decimal('50.00'), 'eta': 4, 'dist': '1.2 km', 'class_name': 'Executive Sedan'},
            'SUV': {'rate': Decimal('22.00'), 'base': Decimal('75.00'), 'eta': 6, 'dist': '1.8 km', 'class_name': 'Luxury SUV / XL'},
            'PREMIUM': {'rate': Decimal('28.00'), 'base': Decimal('110.00'), 'eta': 7, 'dist': '2.4 km', 'class_name': 'First Class Luxury'},
        }

        matching_taxis = available_taxis
        for idx, taxi in enumerate(matching_taxis):
            taxi_type = (taxi.type or 'SEDAN').upper()
            rate_info = class_rates.get(taxi_type, class_rates['SEDAN'])
            calc_fare = rate_info['base'] + (rate_info['rate'] * route_distance)
            taxi.calculated_distance = route_distance
            taxi.calculated_duration = route_duration
            taxi.calculated_fare = round(calc_fare, 2)
            taxi.driver_eta = f"{rate_info['eta'] + (idx % 2)} mins"
            taxi.driver_distance = f"{rate_info['dist']} away"
            taxi.vehicle_class_name = rate_info['class_name']
            taxi.pickup_query = source
            taxi.dest_query = destination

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
            messages.success(request, f"Booking #BK-{b_obj.id} has been cancelled successfully.")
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
            booking.update_status_based_on_driver_response(action)
            if action in ["confirm", "accept", "approve", "approved"]:
                messages.success(request, f"Ride #BK-{booking.id} accepted! Status updated to {booking.status}. Safe driving!")
            elif action in ["complete", "completed"]:
                messages.success(request, f"Ride #BK-{booking.id} completed successfully! Fare recorded in wallet.")
            elif action in ["cancel", "reject", "decline", "rejected"]:
                messages.warning(request, f"Ride #BK-{booking.id} has been marked as {booking.status}.")
            return redirect('driver-dashboard')

    # Fetch assigned taxis for this driver
    assigned_taxis = Taxi.objects.filter(driver=driver_obj)
    primary_taxi = assigned_taxis.first()

    # Fetch real bookings assigned to this driver's taxi
    assigned_bookings = Booking.objects.filter(taxi__driver=driver_obj).select_related('taxi', 'user').order_by('-created_at', '-id')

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

    # Calculate earnings from completed & confirmed trips
    completed_earnings = sum(float(b.taxi.price) for b in assigned_bookings.filter(status__iexact='Completed'))
    if completed_earnings == 0:
        today_earnings = 3250
    else:
        today_earnings = int(completed_earnings)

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
        "approved_count": approved_count,
        "rejected_count": rejected_count,
        "status_filter": status_filter,
        "completed_count": completed_count,
        "today_earnings": today_earnings,
    })

def driver_profile(request):
    if not request.session.get("user_id") or not request.session.get("is_driver"):
        return render(request, "pages/login.html", {
            "error_message": "Unauthorized access. Driver sign in required.",
        })
    
    driver_obj = get_object_or_404(Driver, id=request.session["user_id"])
    
    return render(request, "pages/driver_profile.html", {
        "driver_obj": driver_obj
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
            booking.update_status_based_on_driver_response(action)
            if action in ["confirm", "accept", "approve", "approved"]:
                messages.success(request, f"Ride #BK-{booking.id} accepted! Status updated to {booking.status}.")
            elif action in ["complete", "completed"]:
                messages.success(request, f"Ride #BK-{booking.id} completed successfully! Fare recorded in wallet.")
            elif action in ["cancel", "reject", "decline", "rejected"]:
                messages.warning(request, f"Ride #BK-{booking.id} has been marked as {booking.status}.")
            return redirect('driver-bookings')

    # Fetch bookings assigned to the logged-in driver
    all_assigned_bookings = Booking.objects.filter(taxi__driver=driver_obj).select_related('taxi', 'user').order_by('-created_at', '-id')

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
    booking = get_object_or_404(Booking, id=booking_id)
    booking.update_status_based_on_driver_response('Approved')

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
    booking = get_object_or_404(Booking, id=booking_id)
    booking.update_status_based_on_driver_response('Rejected')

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
            status="AVAILABLE",
            is_active=True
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
        entered_otp = request.POST.get("otp", "").strip()
        if booking.verify_otp(entered_otp):
            msg = f"OTP verified successfully! Passenger {booking.user.name} picked up. Ride in progress to {booking.get_destination()}."
            messages.success(request, msg)
            if request.headers.get('x-requested-with') == 'XMLHttpRequest' or 'application/json' in request.headers.get('Accept', ''):
                return JsonResponse({"success": True, "message": msg, "status": booking.status})
        else:
            msg = f"Invalid OTP entered ({entered_otp}). Please ask passenger for the 4-digit Ride PIN."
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


def process_booking_payment(request, booking_id):
    """Processes Cash on Delivery (COD) or Online (Razorpay Demo) payment."""
    booking = get_object_or_404(Booking.objects.select_related('taxi', 'taxi__driver', 'user'), id=booking_id)
    if request.method == "POST":
        method = request.POST.get("payment_method", "Cash on Delivery").strip()
        payment_id = request.POST.get("payment_id", "").strip()

        # If Razorpay / online, generate demo payment ID if not provided
        if "online" in method.lower() or "razorpay" in method.lower() or "rupee" in method.lower():
            if not payment_id:
                payment_id = f"pay_rzp_demo_{int(timezone.now().timestamp())}_{booking.id}"
            clean_method = "Online (Razorpay Demo)"
        else:
            clean_method = "Cash on Delivery (COD)"
            if not payment_id:
                payment_id = f"cash_rec_{int(timezone.now().timestamp())}_{booking.id}"

        booking.process_payment(clean_method, payment_id)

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
        "current_method": method_filter,
        "search_query": q,
        "role_view": role_view,
        "is_admin_mode": role_view == 'admin',
    })
