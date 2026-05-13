from django.contrib.auth import authenticate, login
from django.shortcuts import render, get_object_or_404
from django.shortcuts import render, redirect
from django.db.models import Sum, Count
from django.utils import timezone
from ..models import *
from ..forms import *
import datetime
