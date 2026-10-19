using System;
using System.Collections.Generic;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Navigation;
using System.Windows.Shapes;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    /// <summary>
    /// Interaction logic for AddBookingPage.xaml
    /// </summary>
    public partial class AddBookingPage : Page
    {
        public AddBookingPage()
        {
            InitializeComponent();
        }

        private void Cancel_Click(object sender, RoutedEventArgs e)
        {

        }

        private int _currentStep = 1;

        private void Next_Click(object sender, RoutedEventArgs e)
        {
            ErrorBanner.Visibility = Visibility.Collapsed;

            if (_currentStep == 1)
            {
                if (DestinationBox.SelectedItem == null)
                {
                    ShowError("Выберите тур.");
                    return;
                }

                if (StartDatePicker.SelectedDate == null ||
                    EndDatePicker.SelectedDate == null)
                {
                    ShowError("Укажите даты поездки.");
                    return;
                }

                if (EndDatePicker.SelectedDate <= StartDatePicker.SelectedDate)
                {
                    ShowError("Дата окончания должна быть позже даты начала.");
                    return;
                }

                if (DestinationBox.SelectedItem is BookingTourDto tour)
                    SelectedTourText.Text = tour.DisplayName;

                BookingDepartureDatePicker.SelectedDate = StartDatePicker.SelectedDate;
                BookingReturnDatePicker.SelectedDate = EndDatePicker.SelectedDate;

                TourPanel.Visibility = Visibility.Collapsed;
                BookingPanel.Visibility = Visibility.Visible;

                CurrentStepTitle.Text = "Шаг 2. Бронирование";
                CurrentStepDescription.Text = "Проверьте данные бронирования.";
                StepCounter.Text = "Шаг 2 из 8";

                BackButton.IsEnabled = true;
                _currentStep = 2;
            }
        }

        private void Back_Click(object sender, RoutedEventArgs e)
        {
            if (_currentStep == 2)
            {
                BookingPanel.Visibility = Visibility.Collapsed;
                TourPanel.Visibility = Visibility.Visible;

                CurrentStepTitle.Text = "Шаг 1. Выбор тура";
                CurrentStepDescription.Text = "Выберите направление и даты поездки.";
                StepCounter.Text = "Шаг 1 из 8";

                BackButton.IsEnabled = false;
                _currentStep = 1;

                ErrorBanner.Visibility = Visibility.Collapsed;
            }
        }

        private void ShowError(string message)
        {
            ErrorText.Text = message;
            ErrorBanner.Visibility = Visibility.Visible;
        }
        private async Task LoadToursAsync()
        {
            var tours = await BookingWizardService.GetToursAsync();
            DestinationBox.ItemsSource = tours;
        }
        private async void Page_Loaded(object sender, RoutedEventArgs e)
        {
            await LoadToursAsync();
        }
    }
}
